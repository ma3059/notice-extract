import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

export default defineConfig({
  plugins: [vue()],
  base: "/",
  server: {
    host: "0.0.0.0",
    port: 5173,
    strictPort: true,

    // 如果你是用 IP 访问（如 192.168.0.180:5173），HMR 更稳
    // 把这里的 host 改成“运行前端那台机器的局域网 IP”
    hmr: {
      host: "192.168.0.182",
      port: 5173,
    },

    proxy: {
      "/api": {
        target: "http://192.168.0.182:8002",
        changeOrigin: true,
      },
    },
  },

  preview: {
    host: "0.0.0.0",
    port: 4173,
    strictPort: true,
  },
});