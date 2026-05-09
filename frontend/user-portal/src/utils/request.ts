import axios from 'axios'
import type { AxiosInstance, InternalAxiosRequestConfig, AxiosResponse } from 'axios'
import { ElMessage } from 'element-plus'

// 后端基址（开发环境默认走 Vite 代理，避免 CORS）
const API_BASE_URL =
  (import.meta as any)?.env?.VITE_API_BASE_URL ||
  '/api/v1'

const request: AxiosInstance = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// 从存储中读取 token（session 优先，其次 local）
const getToken = () =>
  sessionStorage.getItem('token') || localStorage.getItem('token') || ''

request.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = getToken()
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => {
    console.error('请求错误:', error)
    return Promise.reject(error)
  }
)

request.interceptors.response.use(
  (response: AxiosResponse) => {
    const { data } = response
    // 兼容后端统一返回 { code, message, data }
    if (typeof data?.code !== 'undefined') {
      // 业务状态码处理
      const code = data.code
      if (code < 20000 || code >= 30000) {
        // 特定错误码处理：Token失效、过期、被封禁
        if (
          code === 40100 || // UNAUTHORIZED
          code === 40101 || // TOKEN_EXPIRED
          code === 40102 || // TOKEN_INVALID (强制下线)
          code === 40206    // USER_BANNED
        ) {
           ElMessage.error(data.message || '登录已失效，请重新登录')
           sessionStorage.removeItem('token')
           localStorage.removeItem('token')
           // 延迟跳转，确保用户看清提示
           setTimeout(() => {
             window.location.href = '/login'
           }, 1500)
           return Promise.reject(new Error(data.message || 'Auth Error'))
        }

        ElMessage.error(data.message || '请求失败')
        return Promise.reject(new Error(data.message || '请求失败'))
      }
      return data
    }
    return data
  },
  (error) => {
    if (error.response) {
      const { status, data } = error.response
      switch (status) {
        case 401:
          ElMessage.error('未授权，请重新登录')
          sessionStorage.removeItem('token')
          localStorage.removeItem('token')
          window.location.href = '/login'
          break
        case 403:
          ElMessage.error('没有权限访问')
          break
        case 404:
          ElMessage.error('请求的资源不存在')
          break
        case 500:
          ElMessage.error(data?.message || '服务器错误')
          break
        default:
          ElMessage.error(data?.message || '请求失败')
      }
    } else if (error.request) {
      ElMessage.error('网络错误，请检查网络连接')
    } else {
      ElMessage.error('请求配置错误')
    }
    return Promise.reject(error)
  }
)

export default request

