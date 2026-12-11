export const environment = {
  production: true,
  googleClientId:
    (typeof window !== 'undefined' && (window as any).__env?.GOOGLE_CLIENT_ID) || '',
  apiUrl: 'https://api.fcc-app.com.ar/api',
  wsUrl: 'wss://api.fcc-app.com.ar/ws/ordenes/',
  appVersion: '1.0.0'
};

