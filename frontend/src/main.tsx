import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './app/App';
import { preloadScreens } from './app/routes';
import './styles/index.css';

const root = document.getElementById('root');
if (!root) throw new Error('#root is missing from index.html');
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
window.addEventListener('load', preloadScreens, { once: true });
