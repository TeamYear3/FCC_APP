export const environment = {
  production: false,
  googleClientId:
    (typeof window !== 'undefined' && (window as any).__env?.GOOGLE_CLIENT_ID) || '',
  apiUrl: 'http://localhost:8000/api',
  wsUrl: 'ws://localhost:8000/ws/ordenes/',
  appVersion: '1.0.0'
};

