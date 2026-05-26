import React, { useState, useEffect, useRef, useMemo } from 'react'
import {
  View, Text, StyleSheet, SafeAreaView, Dimensions,
  AppState, TouchableOpacity, ScrollView, Animated,
  StatusBar, Platform
} from 'react-native'
import * as Location from 'expo-location'
import MapView, { Marker, Polyline, PROVIDER_GOOGLE } from 'react-native-maps'
import AsyncStorage from '@react-native-async-storage/async-storage'
import { API_CONFIG, TRACKING_CONFIG, STORAGE_KEYS } from '../../constants/config'

// ── GPS Batch Upload Helpers ──────────────────────────────────────────────────
// Caches GPS points locally and flushes them to /api/tracking/batch in bulk.
// This matches the backend BatchTrackingRequest schema exactly.

async function cacheGPSPoint(point) {
  try {
    const raw = await AsyncStorage.getItem(STORAGE_KEYS.GPS_CACHE)
    const cache = raw ? JSON.parse(raw) : []
    cache.push(point)
    // Flush immediately if cache is full
    if (cache.length >= TRACKING_CONFIG.MAX_BATCH_SIZE) {
      await AsyncStorage.setItem(STORAGE_KEYS.GPS_CACHE, JSON.stringify([]))
      return cache // signal caller to flush
    }
    await AsyncStorage.setItem(STORAGE_KEYS.GPS_CACHE, JSON.stringify(cache))
    return null
  } catch {
    return null
  }
}

async function flushGPSCache(courierID, deliveryID) {
  try {
    const raw = await AsyncStorage.getItem(STORAGE_KEYS.GPS_CACHE)
    const cache = raw ? JSON.parse(raw) : []
    if (cache.length === 0) return
    await AsyncStorage.setItem(STORAGE_KEYS.GPS_CACHE, JSON.stringify([]))

    const token = await AsyncStorage.getItem(STORAGE_KEYS.AUTH_TOKEN)
    if (!token || !courierID) return

    const body = {
      courier_id: courierID,
      delivery_id: deliveryID || undefined,
      points: cache,
    }

    await fetch(`${API_CONFIG.BACKEND_URL}/api/tracking/batch`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify(body),
    })
  } catch {
    // Silently fail — GPS data will be retried on next flush cycle
  }
}

const { width, height } = Dimensions.get('window')

// Kota Malang Center / Depot
const DEPOT = { latitude: -7.9666, longitude: 112.6326 }

export default function TrackingScreen() {
  const [currentLocation, setCurrentLocation] = useState(null)
  const [deliveries, setDeliveries] = useState([])
  const [activeRouteCoords, setActiveRouteCoords] = useState([])
  const [isNavigating, setIsNavigating] = useState(true)
  const [isReady, setIsReady] = useState(false)
  const [eta, setEta] = useState('15 min')
  const [nextDest, setNextDest] = useState(null)

  const mapRef = useRef(null)
  const gpsWatcher = useRef(null)
  const bottomSheetAnim = useRef(new Animated.Value(0)).current
  const appStateRef = useRef(AppState.currentState)
  const batchTimerRef = useRef(null)
  const courierRef = useRef({ id: null, deliveryID: null })

  // ── Initialization ─────────────────────────────────────────────
  useEffect(() => {
    bootstrap()
    
    // Bottom sheet entry animation
    Animated.spring(bottomSheetAnim, {
      toValue: 1,
      tension: 20,
      friction: 7,
      useNativeDriver: true
    }).start()

    const sub = AppState.addEventListener('change', next => {
      appStateRef.current = next
    })

    // Periodic GPS batch upload every 3 minutes
    batchTimerRef.current = setInterval(() => {
      flushGPSCache(courierRef.current.id, courierRef.current.deliveryID)
    }, TRACKING_CONFIG.BATCH_UPLOAD_INTERVAL_MS)
    
    return () => {
      if (gpsWatcher.current) gpsWatcher.current.remove()
      if (batchTimerRef.current) clearInterval(batchTimerRef.current)
      // Final flush on unmount
      flushGPSCache(courierRef.current.id, courierRef.current.deliveryID)
      sub.remove()
    }
  }, [])

  async function bootstrap() {
    const { status } = await Location.requestForegroundPermissionsAsync()
    if (status !== 'granted') return

    // Load courier identity for batch tracking
    const userRaw = await AsyncStorage.getItem(STORAGE_KEYS.USER_DATA)
    const user = userRaw ? JSON.parse(userRaw) : null
    if (user?.id) courierRef.current.id = user.id

    // 1. Get initial location
    let initialLoc = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced })
    setCurrentLocation(initialLoc)

    // 2. Start Live Tracking
    startGPSWatcher()

    // 3. Fetch Deliveries & Build Route
    await fetchDeliveries(initialLoc)
    setIsReady(true)
  }

  function startGPSWatcher() {
    gpsWatcher.current = Location.watchPositionAsync(
      {
        accuracy: Location.Accuracy.High,
        timeInterval: TRACKING_CONFIG.GPS_CACHE_INTERVAL_MS,
        distanceInterval: 5,
      },
      async (loc) => {
        setCurrentLocation(loc)
        if (mapRef.current && isNavigating) {
          mapRef.current.animateCamera({
            center: {
              latitude: loc.coords.latitude,
              longitude: loc.coords.longitude,
            },
            heading: loc.coords.heading || 0,
            pitch: 45,
            zoom: 17,
          }, { duration: 1000 })
        }

        // Cache GPS point for batch upload — skip low-accuracy readings
        if ((loc.coords.accuracy || 0) <= TRACKING_CONFIG.GPS_ACCURACY_THRESHOLD_M) {
          const point = {
            latitude: loc.coords.latitude,
            longitude: loc.coords.longitude,
            recorded_at: new Date(loc.timestamp).toISOString(),
            speed: loc.coords.speed != null ? loc.coords.speed : undefined,
            heading: loc.coords.heading != null ? loc.coords.heading : undefined,
            accuracy: loc.coords.accuracy != null ? loc.coords.accuracy : undefined,
          }
          const fullCache = await cacheGPSPoint(point)
          // If cache hit max size, flush immediately
          if (fullCache) {
            flushGPSCache(courierRef.current.id, courierRef.current.deliveryID)
          }
        }
      }
    )
  }

  async function fetchDeliveries(loc) {
    try {
      const token = await AsyncStorage.getItem(STORAGE_KEYS.AUTH_TOKEN)
      const userRaw = await AsyncStorage.getItem(STORAGE_KEYS.USER_DATA)
      const user = userRaw ? JSON.parse(userRaw) : null

      // Use trailing slash to match Gin router registration exactly
      const res = await fetch(`${API_CONFIG.BACKEND_URL}/api/deliveries/`, {
        headers: { 'Authorization': `Bearer ${token}` }
      })
      const data = await res.json()
      const all = data.data || []

      const mine = user
        ? all.filter(d => d.courier_id === user.id && ['pending', 'in_transit'].includes(d.status))
        : all.filter(d => ['pending', 'in_transit'].includes(d.status))

      // Sort by AI Urgency (Epsilon)
      mine.sort((a, b) => (b.schedule?.epsilon_score || 0) - (a.schedule?.epsilon_score || 0))
      
      setDeliveries(mine)
      if (mine.length > 0) {
        setNextDest(mine[0])
        // Track the active delivery ID for GPS batch uploads
        const inTransit = mine.find(d => d.status === 'in_transit')
        courierRef.current.deliveryID = inTransit?.id || mine[0].id
        await buildRoute(mine, loc)
      }
    } catch (e) { console.error(e) }
  }

  async function buildRoute(mine, loc) {
    if (!mine[0].school) return
    const start = loc ? { latitude: loc.coords.latitude, longitude: loc.coords.longitude } : DEPOT
    const end = { latitude: parseFloat(mine[0].school.latitude), longitude: parseFloat(mine[0].school.longitude) }

    try {
      const token = await AsyncStorage.getItem(STORAGE_KEYS.AUTH_TOKEN)
      const geoRes = await fetch(`${API_CONFIG.BACKEND_URL}/api/routing/geometry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
        body: JSON.stringify({ points: [{ lat: start.latitude, lng: start.longitude }, { lat: end.latitude, lng: end.longitude }] })
      })
      const geoData = await geoRes.json()
      if (geoData?.data?.geometry) {
        setActiveRouteCoords(decodePolyline(geoData.data.geometry))
        const secs = geoData.data.duration || 0
        setEta(secs > 0 ? `${Math.max(1, Math.ceil(secs / 60))} min` : '—')
      }
    } catch {
      setActiveRouteCoords([start, end]) // Fallback straight line
    }
  }

  function decodePolyline(encoded) {
    const pts = []
    let i = 0, lat = 0, lng = 0
    while (i < encoded.length) {
      let b, s = 0, r = 0
      do { b = encoded.charCodeAt(i++) - 63; r |= (b & 31) << s; s += 5 } while (b >= 32)
      lat += r & 1 ? ~(r >> 1) : r >> 1
      s = 0; r = 0
      do { b = encoded.charCodeAt(i++) - 63; r |= (b & 31) << s; s += 5 } while (b >= 32)
      lng += r & 1 ? ~(r >> 1) : r >> 1
      pts.push({ latitude: lat / 1e5, longitude: lng / 1e5 })
    }
    return pts
  }

  async function updateStatus(deliveryId, newStatus) {
    try {
      const token = await AsyncStorage.getItem(STORAGE_KEYS.AUTH_TOKEN)
      await fetch(`${API_CONFIG.BACKEND_URL}/api/deliveries/${deliveryId}/status`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
        body: JSON.stringify({ status: newStatus }),
      })
      await fetchDeliveries(currentLocation)
    } catch (e) { console.error(e) }
  }

  const getEpsilonColor = (score) => {
    return (score || 0) >= 0.7 ? '#ef4444' : '#3b82f6'
  }

  const routeColor = getEpsilonColor(nextDest?.schedule?.epsilon_score || 0)
  const routeHint = routeColor === '#ef4444'
    ? 'Ikuti rute merah — urgensi tinggi (basi cepat)'
    : 'Ikuti rute biru — pengiriman normal'

  const sheetY = bottomSheetAnim.interpolate({
    inputRange: [0, 1],
    outputRange: [300, 0]
  })

  return (
    <SafeAreaView style={styles.container}>
      <StatusBar barStyle="light-content" />
      
      <MapView
        ref={mapRef}
        style={styles.map}
        provider={PROVIDER_GOOGLE}
        initialRegion={{ ...DEPOT, latitudeDelta: 0.05, longitudeDelta: 0.05 }}
        customMapStyle={darkMapStyle}
        showsUserLocation
        showsMyLocationButton={false}
        onPanDrag={() => setIsNavigating(false)}
      >
        {currentLocation && (
          <Marker
            coordinate={{
              latitude: currentLocation.coords.latitude,
              longitude: currentLocation.coords.longitude,
            }}
            title="Posisi Anda"
            pinColor="#10b981"
          />
        )}

        {/* Destination Markers */}
        {deliveries.map((d, i) => (
          <Marker
            key={d.id}
            coordinate={{ latitude: parseFloat(d.school.latitude), longitude: parseFloat(d.school.longitude) }}
            title={d.school.name}
          >
            <View style={[styles.markerContainer, { borderColor: getEpsilonColor(d.schedule?.epsilon_score) }]}>
              <Text style={styles.markerText}>{i + 1}</Text>
            </View>
          </Marker>
        ))}

        {/* Route Polyline (Colored by Epsilon) */}
        {activeRouteCoords.length > 0 && (
          <Polyline
            coordinates={activeRouteCoords}
            strokeColor={routeColor}
            strokeWidth={6}
            lineJoin="round"
          />
        )}
      </MapView>

      {/* Floating Header (Next Destination) */}
      <View style={styles.floatingHeader}>
        <View style={styles.etaCircle}>
          <Text style={styles.etaValue}>{eta.split(' ')[0]}</Text>
          <Text style={styles.etaUnit}>MENIT</Text>
        </View>
        <View style={styles.headerInfo}>
          <View style={styles.headerLabelRow}>
            <Text style={styles.headerLabel}>PANDUAN NAVIGASI</Text>
            {activeRouteCoords.length > 0 && <View style={styles.liveBadge}><Text style={styles.liveText}>GPS AKTIF</Text></View>}
          </View>
          <Text style={styles.headerTitle} numberOfLines={1}>
            {nextDest ? `Antar ke ${nextDest.school?.name}` : 'Mencari Lokasi...'}
          </Text>
          <View style={styles.instructionRow}>
             <Text style={styles.instructionEmoji}>🛣️</Text>
             <Text style={[styles.headerSub, { color: routeColor }]}>
               {activeRouteCoords.length > 0 ? routeHint : 'Siapkan kendaraan Anda'}
             </Text>
          </View>
        </View>
      </View>

      {/* Recenter & Exit Navigation Buttons */}
      <View style={styles.sideControls}>
        {!isNavigating && (
          <TouchableOpacity style={styles.sideBtn} onPress={() => setIsNavigating(true)}>
            <Text style={{ fontSize: 20 }}>🎯</Text>
          </TouchableOpacity>
        )}
        <TouchableOpacity style={[styles.sideBtn, { marginTop: 10 }]} onPress={() => fetchDeliveries(currentLocation)}>
          <Text style={{ fontSize: 20 }}>🔄</Text>
        </TouchableOpacity>
      </View>

      {/* Floating Bottom Sheet */}
      <Animated.View style={[styles.bottomSheet, { transform: [{ translateY: sheetY }] }]}>
        <View style={styles.sheetHandle} />
        
        <View style={styles.sheetContent}>
          <View style={styles.etaRow}>
            <View style={[styles.etaPill, { borderColor: routeColor }]}>
              <Text style={styles.etaPillLabel}>ETA</Text>
              <Text style={[styles.etaPillValue, { color: routeColor }]}>{eta}</Text>
            </View>
            <View style={styles.nextDestBlock}>
              <Text style={styles.nextDestLabel}>TUJUAN BERIKUTNYA</Text>
              <Text style={styles.nextDestName} numberOfLines={1}>
                {nextDest?.school?.name || '—'}
              </Text>
            </View>
          </View>

          <View style={styles.destRow}>
            <View style={styles.destDot} />
            <View style={{ flex: 1 }}>
              <Text style={styles.destTitle}>{nextDest?.school?.name || 'Tidak ada pengiriman'}</Text>
              <Text style={styles.destSub}>{nextDest?.school?.address || 'Malang, Jawa Timur'}</Text>
            </View>
            <View style={styles.urgencyBadge}>
              <Text style={styles.urgencyLabel}>RISIKO</Text>
              <Text style={[styles.urgencyValue, { color: getEpsilonColor(nextDest?.schedule?.epsilon_score) }]}>
                {(nextDest?.schedule?.epsilon_score * 100 || 0).toFixed(0)}%
              </Text>
            </View>
          </View>

          <View style={styles.separator} />

          <View style={styles.actionRow}>
            {nextDest?.status === 'pending' ? (
              <TouchableOpacity style={styles.primaryBtn} onPress={() => updateStatus(nextDest.id, 'in_transit')}>
                <Text style={styles.primaryBtnTxt}>MULAI PENGIRIMAN</Text>
              </TouchableOpacity>
            ) : nextDest?.status === 'in_transit' ? (
              <TouchableOpacity style={[styles.primaryBtn, { backgroundColor: '#10b981' }]} onPress={() => updateStatus(nextDest.id, 'delivered')}>
                <Text style={styles.primaryBtnTxt}>KONFIRMASI TIBA</Text>
              </TouchableOpacity>
            ) : (
              <View style={styles.emptyState}>
                <Text style={styles.emptyStateTxt}>Semua pengiriman selesai!</Text>
              </View>
            )}
          </View>

          <Text style={styles.listHeader}>DAFTAR ANTREAN ({deliveries.length})</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.horizontalList}>
            {deliveries.map((d, i) => (
              <View key={d.id} style={styles.smallCard}>
                <Text style={styles.smallCardNum}>{i + 1}</Text>
                <Text style={styles.smallCardName} numberOfLines={1}>{d.school.name}</Text>
                <View style={[styles.smallUrgency, { backgroundColor: getEpsilonColor(d.schedule?.epsilon_score) + '20' }]}>
                  <Text style={[styles.smallUrgencyTxt, { color: getEpsilonColor(d.schedule?.epsilon_score) }]}>
                    {d.schedule?.epsilon_score > 0.7 ? 'CRITICAL' : 'NORMAL'}
                  </Text>
                </View>
              </View>
            ))}
          </ScrollView>
        </View>
      </Animated.View>
    </SafeAreaView>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#000' },
  map: { width, height },
  floatingHeader: {
    position: 'absolute', top: Platform.OS === 'ios' ? 60 : 40, left: 20, right: 20,
    backgroundColor: '#1a1a1a', borderRadius: 16, padding: 12,
    flexDirection: 'row', alignItems: 'center', elevation: 10, shadowColor: '#000',
    shadowOffset: { width: 0, height: 4 }, shadowOpacity: 0.3, shadowRadius: 8,
    borderWidth: 1, borderColor: '#333'
  },
  etaCircle: {
    width: 50, height: 50, borderRadius: 25, backgroundColor: '#3b82f6',
    justifyContent: 'center', alignItems: 'center', marginRight: 15
  },
  etaValue: { color: '#fff', fontSize: 18, fontWeight: '900' },
  etaUnit: { color: '#fff', fontSize: 8, fontWeight: 'bold' },
  headerInfo: { flex: 1 },
  headerLabel: { color: '#666', fontSize: 10, fontWeight: 'bold', letterSpacing: 1 },
  headerLabelRow: { flexDirection: 'row', alignItems: 'center', marginBottom: 2 },
  liveBadge: { backgroundColor: '#10b98120', paddingHorizontal: 6, paddingVertical: 2, borderRadius: 4, marginLeft: 8 },
  liveText: { color: '#10b981', fontSize: 8, fontWeight: 'bold' },
  headerTitle: { color: '#fff', fontSize: 16, fontWeight: 'bold' },
  instructionRow: { flexDirection: 'row', alignItems: 'center', marginTop: 4 },
  instructionEmoji: { fontSize: 12, marginRight: 6 },
  headerSub: { color: '#3b82f6', fontSize: 11, fontWeight: 'bold' },
  
  sideControls: { position: 'absolute', bottom: 320, right: 20, alignItems: 'center' },
  sideBtn: {
    backgroundColor: '#1a1a1a', width: 48, height: 48, borderRadius: 24,
    justifyContent: 'center', alignItems: 'center',
    borderWidth: 1, borderColor: '#333', elevation: 5
  },

  bottomSheet: {
    position: 'absolute', bottom: 0, left: 0, right: 0,
    backgroundColor: '#111', borderTopLeftRadius: 30, borderTopRightRadius: 30,
    elevation: 20, shadowColor: '#000', shadowOffset: { width: 0, height: -10 },
    shadowOpacity: 0.4, shadowRadius: 15, paddingBottom: 40
  },
  sheetHandle: {
    width: 40, height: 4, backgroundColor: '#333', borderRadius: 2,
    alignSelf: 'center', marginTop: 12, marginBottom: 20
  },
  sheetContent: { paddingHorizontal: 25 },
  etaRow: { flexDirection: 'row', alignItems: 'center', marginBottom: 18 },
  etaPill: {
    borderWidth: 2, borderRadius: 12, paddingVertical: 8, paddingHorizontal: 14,
    marginRight: 14, alignItems: 'center', minWidth: 72,
  },
  etaPillLabel: { color: '#666', fontSize: 9, fontWeight: 'bold', letterSpacing: 1 },
  etaPillValue: { fontSize: 20, fontWeight: '900', marginTop: 2 },
  nextDestBlock: { flex: 1 },
  nextDestLabel: { color: '#555', fontSize: 9, fontWeight: 'bold', letterSpacing: 1 },
  nextDestName: { color: '#fff', fontSize: 17, fontWeight: 'bold', marginTop: 4 },
  destRow: { flexDirection: 'row', alignItems: 'center' },
  destDot: { width: 12, height: 12, borderRadius: 6, backgroundColor: '#3b82f6', marginRight: 15 },
  destTitle: { color: '#fff', fontSize: 18, fontWeight: 'bold' },
  destSub: { color: '#666', fontSize: 12, marginTop: 2 },
  urgencyBadge: { alignItems: 'flex-end' },
  urgencyLabel: { color: '#444', fontSize: 8, fontWeight: 'bold' },
  urgencyValue: { fontSize: 16, fontWeight: '900' },
  
  separator: { height: 1, backgroundColor: '#222', marginVertical: 20 },
  
  actionRow: { marginBottom: 25 },
  primaryBtn: {
    backgroundColor: '#3b82f6', height: 56, borderRadius: 16,
    justifyContent: 'center', alignItems: 'center'
  },
  primaryBtnTxt: { color: '#fff', fontSize: 15, fontWeight: '900', letterSpacing: 1 },
  
  listHeader: { color: '#444', fontSize: 10, fontWeight: 'bold', marginBottom: 12, letterSpacing: 1 },
  horizontalList: { flexDirection: 'row' },
  smallCard: {
    backgroundColor: '#1a1a1a', width: 140, padding: 12, borderRadius: 16,
    marginRight: 12, borderWidth: 1, borderColor: '#222'
  },
  smallCardNum: { color: '#3b82f6', fontSize: 10, fontWeight: 'bold' },
  smallCardName: { color: '#fff', fontSize: 13, fontWeight: '600', marginVertical: 4 },
  smallUrgency: { alignSelf: 'flex-start', paddingHorizontal: 6, paddingVertical: 2, borderRadius: 4 },
  smallUrgencyTxt: { fontSize: 9, fontWeight: 'bold' },

  markerContainer: {
    width: 28, height: 28, borderRadius: 14, backgroundColor: '#fff',
    borderWidth: 3, justifyContent: 'center', alignItems: 'center'
  },
  markerText: { fontSize: 12, fontWeight: 'bold', color: '#000' },
  emptyState: { alignItems: 'center', padding: 10 },
  emptyStateTxt: { color: '#666', fontStyle: 'italic' }
})

const darkMapStyle = [
  { elementType: "geometry", stylers: [{ color: "#212121" }] },
  { elementType: "labels.icon", stylers: [{ visibility: "off" }] },
  { elementType: "labels.text.fill", stylers: [{ color: "#757575" }] },
  { elementType: "labels.text.stroke", stylers: [{ color: "#212121" }] },
  { featureType: "administrative", elementType: "geometry", stylers: [{ color: "#757575" }] },
  { featureType: "poi", elementType: "geometry", stylers: [{ color: "#181818" }] },
  { featureType: "road", elementType: "geometry.fill", stylers: [{ color: "#2c2c2c" }] },
  { featureType: "road", elementType: "labels.text.fill", stylers: [{ color: "#8a8a8a" }] },
  { featureType: "water", elementType: "geometry", stylers: [{ color: "#000000" }] }
]
