import axios, { type InternalAxiosRequestConfig, type AxiosResponse } from "axios";
import qs from "qs";
import { ApiCodeEnum } from "@/enums/api/code-enum";
import { AuthStorage, redirectToLogin } from "@/utils/auth";
import { useTokenRefresh } from "@/composables/auth/useTokenRefresh";
import { authConfig } from "@/settings";
import { ElMessage } from "element-plus";

// 初始化token刷新组合式函数
const { refreshTokenAndRetry } = useTokenRefresh();

/**
 * 创建 HTTP 请求实例
 */
const httpRequest = axios.create({
  baseURL: import.meta.env.VITE_APP_BASE_API,
  timeout: 50000,
  headers: { "Content-Type": "application/json;charset=utf-8" },
  paramsSerializer: (params) => qs.stringify(params),
});

/**
 * 请求拦截器 - 添加 Authorization 头
 */
httpRequest.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const accessToken = AuthStorage.getAccessToken();
    const baseApi = import.meta.env.VITE_APP_BASE_API || "";

    // 兼容历史接口写法：当 baseURL=/api 且 url 也以 /api 开头时，避免拼成 /api/api/...
    if (baseApi && typeof config.url === "string" && config.url.startsWith(`${baseApi}/`)) {
      config.url = config.url.slice(baseApi.length);
    }

    // 如果 Authorization 设置为 no-auth，则不携带 Token
    if (config.headers.Authorization !== "no-auth" && accessToken) {
      config.headers.Authorization = `Bearer ${accessToken}`;
    } else {
      delete config.headers.Authorization;
    }

    return config;
  },
  (error) => {
    console.error("Request interceptor error:", error);
    return Promise.reject(error);
  }
);

/**
 * 响应拦截器 - 统一处理响应和错误
 */
httpRequest.interceptors.response.use(
  (response: AxiosResponse<ApiResponse>) => {
    // 如果响应是二进制数据，则直接返回response对象（用于文件下载、Excel导出、图片显示等）
    if (response.config.responseType === "blob" || response.config.responseType === "arraybuffer") {
      return response;
    }

    // 兼容后端统一返回 { code, message, data }
    const code = response.data?.code;
    const data = response.data?.data;
    const message = response.data?.message;

    // 请求成功
    if (code === ApiCodeEnum.SUCCESS) {
      return data;
    }

    // 业务错误，显示后端 message 字段
    ElMessage.error(message || "请求失败");
    return Promise.reject(new Error(message || "请求失败"));
  },
  async (error) => {
    console.error("Response interceptor error:", error);

    const { config, response } = error;

    // 网络错误或服务器无响应
    if (!response) {
      ElMessage.error("网络连接失败，请检查网络设置");
      return Promise.reject(error);
    }

    // 兼容后端统一返回 { code, message, data }
    const code = response.data?.code;
    const message = response.data?.message;

    switch (code) {
      case ApiCodeEnum.ACCESS_TOKEN_INVALID:
      case ApiCodeEnum.TOKEN_EXPIRED:
        // Access Token 过期
        if (authConfig.enableTokenRefresh) {
          // 启用了token刷新，尝试刷新
          return refreshTokenAndRetry(config, httpRequest);
        } else {
          // 未启用token刷新，直接跳转登录页
          await redirectToLogin(message || "登录已过期，请重新登录");
          return Promise.reject(new Error(message || "Access Token Invalid"));
        }

      case ApiCodeEnum.REFRESH_TOKEN_INVALID:
      case ApiCodeEnum.UNAUTHORIZED:
      case ApiCodeEnum.TOKEN_INVALID:
        // 登录失效或强制下线
        await redirectToLogin(message || "登录已失效，请重新登录");
        return Promise.reject(new Error(message || "Login Invalid"));

      case ApiCodeEnum.USER_BANNED:
        // 账号被封禁
        await redirectToLogin(message || "您的账号已被封禁");
        return Promise.reject(new Error(message || "User Banned"));

      default:
        ElMessage.error(message || "请求失败");
        return Promise.reject(new Error(message || "请求失败"));
    }
  }
);

export default httpRequest;
