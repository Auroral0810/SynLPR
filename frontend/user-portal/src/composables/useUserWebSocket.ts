import { watch, onUnmounted } from 'vue'
import { useUserStore } from '@/store/user'
import { ElMessageBox } from 'element-plus'

export function useUserWebSocket() {
  const userStore = useUserStore()
  let ws: WebSocket | null = null
  let reconnectTimer: any = null
  let isForcedLogout = false

  const connect = () => {
    if (!userStore.token || !userStore.userInfo.id || isForcedLogout) return

    // 默认走当前站点 + /api/v1，配合 Vite 代理可避免跨域问题
    const wsBase =
      (import.meta as any)?.env?.VITE_WS_BASE_URL ||
      `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}/api/v1`
    
    // 构建 WebSocket URL
    const wsUrl = `${wsBase}/ws/user/${userStore.userInfo.id}?token=${userStore.token}`

    ws = new WebSocket(wsUrl)

    ws.onopen = () => {
      console.log('[WebSocket] User connection established')
    }

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data)
        // 处理强制下线
        if (data.type === 'force_logout') {
          handleForceLogout(data.message)
        }
        // 处理封禁 (如果需要单独处理)
        else if (data.type === 'user_banned') {
            handleForceLogout(data.message || '您的账号已被封禁')
        }
      } catch (e) {
        console.error('[WebSocket] Message parse error', e)
      }
    }

    ws.onclose = (e) => {
      console.log('[WebSocket] Disconnected', e.code)
      // 如果不是因为强制下线而关闭，且用户仍处于登录状态，则尝试重连
      if (!isForcedLogout && userStore.isLoggedIn) {
        if (reconnectTimer) clearTimeout(reconnectTimer)
        reconnectTimer = setTimeout(connect, 5000)
      }
    }
    
    ws.onerror = (e) => {
        console.error('[WebSocket] Error', e)
        ws?.close()
    }
  }

  const close = () => {
     if (ws) {
         ws.close()
         ws = null
     }
     if (reconnectTimer) {
         clearTimeout(reconnectTimer)
         reconnectTimer = null
     }
  }

  const handleForceLogout = (msg: string) => {
      isForcedLogout = true
      close() // 停止重连
      
      ElMessageBox.alert(msg || '您已被管理员强制下线，请重新登录', '下线通知', {
          confirmButtonText: '确定',
          type: 'warning',
          showClose: false,
          closeOnClickModal: false,
          closeOnPressEscape: false,
          callback: async () => {
              try {
                  // 清理状态
                  await userStore.logout()
              } catch (e) {
                  // ignore
              } finally {
                  window.location.href = '/login'
              }
          }
      })
  }

  // 监听登录状态变化
  watch(() => userStore.isLoggedIn, (val) => {
      if (val) {
          isForcedLogout = false
          connect()
      } else {
          close()
      }
  }, { immediate: true })

  onUnmounted(() => {
      close()
  })
}
