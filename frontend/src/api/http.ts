import axios from "axios";

export const http = axios.create({
  baseURL: "", // 走 Vite proxy
  timeout: 120000
});

http.interceptors.response.use(
  (resp) => resp,
  (err) => {
    const msg =
      err?.response?.data?.detail ||
      err?.response?.data?.message ||
      err?.message ||
      "请求失败";
    return Promise.reject(new Error(msg));
  }
);
