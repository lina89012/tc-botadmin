import React from 'react';
import { createRoot } from 'react-dom/client';
import bridge from '@vkontakte/vk-bridge';
import App from './App.jsx';

bridge.send('VKWebAppInit').catch(() => {
  console.log('VKWebAppInit unavailable (probably dev mode).');
});

createRoot(document.getElementById('root')).render(<App />);
