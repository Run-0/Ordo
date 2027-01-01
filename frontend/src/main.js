import { createApp } from 'vue';
import './styles/ios-theme.css';
import './styles/ios-motion.css';
import { iosSlideDirective } from './utils/iosSegIndicator.js';
import App from './App.vue';

const BENIGN_RESIZE_OBSERVER_RE = /^ResizeObserver loop (?:completed with undelivered notifications|limit exceeded)\.?$/;
if (typeof window !== 'undefined') {
  window.addEventListener('error', (event) => {
    const msg = typeof event?.message === 'string' ? event.message.trim() : '';
    if (BENIGN_RESIZE_OBSERVER_RE.test(msg)) {
      event.stopImmediatePropagation();
      event.preventDefault();
    }
  });
}

const app = createApp(App);
app.directive('ios-slide', iosSlideDirective);
app.mount('#app');
