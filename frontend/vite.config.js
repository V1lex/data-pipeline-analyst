import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({ plugins: [react()], server: { proxy: { '/api': {
  target: process.env.DPA_API_TARGET || 'http://127.0.0.1:8000',
  configure: proxy => proxy.on('proxyReq', (proxyRequest, request) => {
    if (request.headers.host) proxyRequest.setHeader('Host', request.headers.host);
  }),
} } } });
