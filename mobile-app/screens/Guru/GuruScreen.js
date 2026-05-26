import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  View, Text, StyleSheet, TouchableOpacity, Alert, ActivityIndicator,
  TextInput, ScrollView, Dimensions, Platform
} from 'react-native';
import MapView, { Marker, Polyline } from 'react-native-maps';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { API_CONFIG, STORAGE_KEYS } from '../../constants/config';
import axios from 'axios';

const { width } = Dimensions.get('window');

export default function GuruScreen({ navigation }) {
  const [userData, setUserData] = useState(null);
  const [deliveries, setDeliveries] = useState([]);
  const [loading, setLoading] = useState(true);
  const [feedback, setFeedback] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [courierLocation, setCourierLocation] = useState(null);
  const [routeCoords, setRouteCoords] = useState([]);
  const pollRef = useRef(null);

  const activeDelivery = deliveries.find(d => d.status === 'in_transit');
  const school = activeDelivery?.school;

  const loadData = useCallback(async () => {
    try {
      const storedUser = await AsyncStorage.getItem(STORAGE_KEYS.USER_DATA);
      if (storedUser) setUserData(JSON.parse(storedUser));
      await fetchDeliveries();
    } catch (e) {
      console.error(e);
    }
  }, []);

  useEffect(() => {
    loadData();
    pollRef.current = setInterval(() => {
      fetchDeliveries(true);
    }, 15000);
    return () => clearInterval(pollRef.current);
  }, [loadData]);

  async function fetchDeliveries(silent = false) {
    try {
      const token = await AsyncStorage.getItem(STORAGE_KEYS.AUTH_TOKEN);
      const res = await axios.get(`${API_CONFIG.BACKEND_URL}/api/deliveries/`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      const list = res.data.data || [];
      setDeliveries(list);

      const inTransit = list.find(d => d.status === 'in_transit' && d.courier_id);
      if (inTransit?.courier_id) {
        await fetchCourierTracking(inTransit.courier_id, inTransit);
      } else {
        setCourierLocation(null);
        setRouteCoords([]);
      }
    } catch (err) {
      if (!silent) console.error('Error fetching deliveries:', err);
    } finally {
      setLoading(false);
    }
  }

  async function fetchCourierTracking(courierId, delivery) {
    try {
      const token = await AsyncStorage.getItem(STORAGE_KEYS.AUTH_TOKEN);
      const res = await axios.get(
        `${API_CONFIG.BACKEND_URL}/api/tracking/history/${courierId}`,
        { headers: { Authorization: `Bearer ${token}` } }
      );
      const tracks = res.data.data || [];
      if (tracks.length > 0) {
        const latest = tracks[0];
        const loc = { latitude: latest.latitude, longitude: latest.longitude };
        setCourierLocation(loc);
        if (delivery?.school) {
          const dest = {
            latitude: parseFloat(delivery.school.latitude),
            longitude: parseFloat(delivery.school.longitude),
          };
          setRouteCoords([loc, dest]);
        }
      }
    } catch (e) {
      console.error('Tracking fetch failed:', e);
    }
  }

  async function handleLogout() {
    await AsyncStorage.removeItem(STORAGE_KEYS.AUTH_TOKEN);
    await AsyncStorage.removeItem(STORAGE_KEYS.USER_DATA);
    navigation.replace('LoginScreen');
  }

  async function submitFeedback() {
    if (!feedback.trim()) return;
    setSubmitting(true);
    try {
      const token = await AsyncStorage.getItem(STORAGE_KEYS.AUTH_TOKEN);
      await axios.post(`${API_CONFIG.BACKEND_URL}/api/feedbacks/`, { message: feedback }, {
        headers: { Authorization: `Bearer ${token}` }
      });
      Alert.alert('Sukses', 'Feedback berhasil dikirim!');
      setFeedback('');
    } catch (err) {
      Alert.alert('Gagal', 'Gagal mengirim feedback.');
    } finally {
      setSubmitting(false);
    }
  }

  async function markHoliday() {
    Alert.alert(
      'Konfirmasi Libur',
      'Apakah Anda yakin sekolah hari ini libur? Ini akan MEMBATALKAN semua pengiriman makanan hari ini.',
      [
        { text: 'Batal', style: 'cancel' },
        {
          text: 'Ya, Libur',
          style: 'destructive',
          onPress: async () => {
            try {
              const token = await AsyncStorage.getItem(STORAGE_KEYS.AUTH_TOKEN);
              await axios.put(`${API_CONFIG.BACKEND_URL}/api/deliveries/cancel-for-school`, {}, {
                headers: { Authorization: `Bearer ${token}` }
              });
              Alert.alert('Dibatalkan', 'Pengiriman hari ini telah dibatalkan.');
              fetchDeliveries();
            } catch {
              Alert.alert('Gagal', 'Gagal membatalkan pengiriman.');
            }
          }
        }
      ]
    );
  }

  const urgencyColor = (activeDelivery?.schedule?.epsilon_score || 0) >= 0.7 ? '#ef4444' : '#3b82f6';

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#059669" />
      </View>
    );
  }

  return (
    <ScrollView style={styles.container}>
      <View style={styles.header}>
        <View>
          <Text style={styles.greeting}>Halo, {userData?.name}</Text>
          <Text style={styles.subtitle}>Dashboard Guru Sekolah</Text>
        </View>
        <TouchableOpacity style={styles.logoutBtn} onPress={handleLogout}>
          <Text style={styles.logoutText}>Keluar</Text>
        </TouchableOpacity>
      </View>

      {activeDelivery && school && (
        <View style={styles.trackingSection}>
          <Text style={styles.trackingTitle}>🚚 Kurir Menuju Sekolah Anda</Text>
          <Text style={styles.trackingSub}>
            {activeDelivery.courier?.name || 'Kurir'} — {school.name}
          </Text>
          <MapView
            style={styles.map}
            initialRegion={{
              latitude: parseFloat(school.latitude),
              longitude: parseFloat(school.longitude),
              latitudeDelta: 0.04,
              longitudeDelta: 0.04,
            }}
            region={courierLocation ? {
              latitude: (courierLocation.latitude + parseFloat(school.latitude)) / 2,
              longitude: (courierLocation.longitude + parseFloat(school.longitude)) / 2,
              latitudeDelta: 0.05,
              longitudeDelta: 0.05,
            } : undefined}
          >
            <Marker
              coordinate={{
                latitude: parseFloat(school.latitude),
                longitude: parseFloat(school.longitude),
              }}
              title={school.name}
              pinColor="#059669"
            />
            {courierLocation && (
              <Marker coordinate={courierLocation} title="Posisi Kurir" pinColor="#3b82f6" />
            )}
            {routeCoords.length >= 2 && (
              <Polyline coordinates={routeCoords} strokeColor={urgencyColor} strokeWidth={4} />
            )}
          </MapView>
          {!courierLocation && (
            <Text style={styles.gpsHint}>Menunggu sinyal GPS kurir...</Text>
          )}
        </View>
      )}

      <View style={styles.actionHeader}>
        <Text style={styles.sectionTitle}>Status Pengiriman Hari Ini</Text>
        <TouchableOpacity style={styles.holidayBtn} onPress={markHoliday}>
          <Text style={styles.holidayText}>Sekolah Libur ❌</Text>
        </TouchableOpacity>
      </View>

      {deliveries.length === 0 ? (
        <Text style={styles.noData}>Belum ada pengiriman untuk sekolah ini.</Text>
      ) : (
        deliveries.map(item => (
          <View key={item.id} style={styles.card}>
            <Text style={styles.schoolName}>{item.school?.name}</Text>
            <View style={styles.row}>
              <Text style={styles.label}>Kurir:</Text>
              <Text style={styles.value}>{item.courier?.name || 'Belum ditugaskan'}</Text>
            </View>
            <View style={styles.row}>
              <Text style={styles.label}>Menu:</Text>
              <Text style={styles.value}>{item.schedule?.menu?.name || '-'}</Text>
            </View>
            <View style={styles.row}>
              <Text style={styles.label}>Status:</Text>
              <Text style={[styles.status, item.status === 'delivered' ? styles.statusSuccess : styles.statusWarning]}>
                {item.status.toUpperCase()}
              </Text>
            </View>
          </View>
        ))
      )}

      <View style={styles.feedbackSection}>
        <Text style={styles.sectionTitle}>Beri Feedback Menu Hari Ini</Text>
        <TextInput
          style={styles.textArea}
          multiline
          numberOfLines={4}
          placeholder="Tuliskan komentar atau masukan untuk makanan hari ini..."
          placeholderTextColor="#6b7280"
          value={feedback}
          onChangeText={setFeedback}
        />
        <TouchableOpacity
          style={[styles.submitBtn, submitting && styles.disabledBtn]}
          onPress={submitFeedback}
          disabled={submitting}
        >
          <Text style={styles.submitBtnText}>{submitting ? 'Mengirim...' : 'Kirim Feedback'}</Text>
        </TouchableOpacity>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f3f4f6' },
  center: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  header: {
    flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center',
    padding: 20, backgroundColor: '#ffffff',
    borderBottomWidth: 1, borderBottomColor: '#e5e7eb',
  },
  greeting: { fontSize: 20, fontWeight: 'bold', color: '#111827' },
  subtitle: { fontSize: 14, color: '#6b7280', marginTop: 2 },
  logoutBtn: { backgroundColor: '#ef4444', paddingHorizontal: 12, paddingVertical: 6, borderRadius: 6 },
  logoutText: { color: '#ffffff', fontSize: 12, fontWeight: 'bold' },
  trackingSection: {
    margin: 16, backgroundColor: '#fff', borderRadius: 16, padding: 12,
    borderWidth: 1, borderColor: '#e5e7eb',
  },
  trackingTitle: { fontSize: 16, fontWeight: 'bold', color: '#111827' },
  trackingSub: { fontSize: 13, color: '#6b7280', marginBottom: 10 },
  map: { width: width - 56, height: 220, borderRadius: 12 },
  gpsHint: { fontSize: 12, color: '#9ca3af', marginTop: 8, fontStyle: 'italic' },
  sectionTitle: { fontSize: 16, fontWeight: 'bold', color: '#374151' },
  actionHeader: {
    flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center',
    marginHorizontal: 20, marginTop: 12, marginBottom: 10,
  },
  holidayBtn: {
    backgroundColor: '#fee2e2', paddingHorizontal: 12, paddingVertical: 6,
    borderRadius: 6, borderWidth: 1, borderColor: '#fca5a5',
  },
  holidayText: { color: '#b91c1c', fontSize: 12, fontWeight: 'bold' },
  noData: { marginHorizontal: 20, color: '#6b7280', fontStyle: 'italic' },
  card: {
    backgroundColor: '#ffffff', marginHorizontal: 20, marginBottom: 12, padding: 16,
    borderRadius: 12, elevation: 2,
  },
  schoolName: { fontSize: 18, fontWeight: 'bold', color: '#1f2937', marginBottom: 12 },
  row: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 8 },
  label: { color: '#6b7280', fontSize: 14 },
  value: { color: '#111827', fontSize: 14, fontWeight: '500' },
  status: { fontWeight: 'bold' },
  statusSuccess: { color: '#10b981' },
  statusWarning: { color: '#f59e0b' },
  feedbackSection: { margin: 20, backgroundColor: '#ffffff', padding: 16, borderRadius: 12 },
  textArea: {
    backgroundColor: '#f9fafb', borderWidth: 1, borderColor: '#d1d5db',
    borderRadius: 8, padding: 12, color: '#111827', minHeight: 100,
    textAlignVertical: 'top', marginBottom: 12,
  },
  submitBtn: { backgroundColor: '#059669', paddingVertical: 12, borderRadius: 8, alignItems: 'center' },
  disabledBtn: { opacity: 0.7 },
  submitBtnText: { color: '#ffffff', fontWeight: 'bold', fontSize: 14 },
});
