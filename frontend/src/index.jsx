import React from 'react';
import ReactDOM from 'react-dom/client';
import './styles/tokens.css';
import './styles/reset.css';
import { ThemeProvider } from './contexts/ThemeContext';
import App from './App';
import { keepClicksDuringTransitions } from './utils/viewTransition';
keepClicksDuringTransitions(document);
const root = ReactDOM.createRoot(document.getElementById('root'));
root.render(
  <React.StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </React.StrictMode>
);