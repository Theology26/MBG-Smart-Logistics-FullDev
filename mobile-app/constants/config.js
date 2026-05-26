// ============================================================================
// MBG Smart Logistics — API Service Constants
// ============================================================================

import { Platform } from 'react-native';
import Constants from 'expo-constants';

// Get the packager's host IP address dynamically during development
const getDevHostIp = () => {
  const hostUri = Constants.expoConfig?.hostUri || Constants.manifest?.hostUri;
  if (hostUri) {
    return hostUri.split(':')[0];
  }
  return Platform.OS === 'android' ? '10.0.2.2' : '127.0.0.1';
};

const DEFAULT_HOST = getDevHostIp();

export const API_CONFIG = {
  BACKEND_URL: process.env.EXPO_PUBLIC_BACKEND_URL || `http://${DEFAULT_HOST}:8080`,
  AI_SERVICE_URL: process.env.EXPO_PUBLIC_AI_URL || `http://${DEFAULT_HOST}:9000`,

  // Timeouts
  DEFAULT_TIMEOUT_MS: 30000,
  OCR_TIMEOUT_MS: 60000,
}

// GPS Tracking configuration (Batch Cache & Sync)
export const TRACKING_CONFIG = {
  GPS_CACHE_INTERVAL_MS: 10 * 1000,       // Cache a GPS point every 10 seconds
  BATCH_UPLOAD_INTERVAL_MS: 3 * 60 * 1000, // Upload batch every 3 minutes
  MAX_BATCH_SIZE: 50,                       // Flush if cache hits 50 points
  GPS_ACCURACY_THRESHOLD_M: 20,            // Discard readings > 20m accuracy
}

// AsyncStorage keys
export const STORAGE_KEYS = {
  AUTH_TOKEN: '@mbg_token',
  USER_DATA: '@mbg_user',
  GPS_CACHE: '@mbg_gps_cache',
}
