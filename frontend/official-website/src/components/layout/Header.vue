<template>
  <header class="header" :class="{ 'is-scrolled': isScrolled }">
    <div class="header-container">
      <div class="logo" @click="goHome">
        <div class="logo-icon">
          <img src="@/assets/icons/logo.svg" alt="SynLPR" />
        </div>
        <div class="logo-text">
          <span class="brand">SynLPR</span>
          <span class="tag">LPR</span>
        </div>
      </div>
      
      <nav class="nav-menu">
        <button
          v-for="item in navItems"
          :key="item.path"
          class="nav-item"
          :class="{ active: currentPath === item.path }"
          type="button"
          @click="goRoute(item.path)"
        >
          {{ $t(`nav.${item.key}`) }}
        </button>
      </nav>
      
      <div class="header-actions">
        <el-dropdown @command="handleLanguageChange" trigger="hover" popper-class="lang-dropdown">
          <span class="language-switcher">
            <span class="lang-icon" style="font-size: 16px; margin-right: 4px; opacity: 0.6;">🌐</span>
            {{ currentLanguageLabel }}
            <el-icon class="arrow-icon"><ArrowDown /></el-icon>
          </span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item 
                v-for="lang in languages" 
                :key="lang.value"
                :command="lang.value"
                :class="{ 'is-active': currentLocale === lang.value }"
              >
                {{ lang.label }}
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        
        <div class="divider"></div>

        <template v-if="!isLoggedIn">
          <div class="login-link" @click="goPortalLogin" style="cursor: pointer;">
            {{ $t('nav.login') }}
          </div>
          <button class="register-btn" @click="goPortalRegister">
            {{ $t('nav.register') }}
          </button>
        </template>
        <template v-else>
          <el-dropdown @command="handleUserAction" trigger="click">
            <div class="user-profile">
              <el-avatar :size="32" class="user-avatar" :src="userInfo?.avatar">
                {{ userInfo?.nickname?.charAt(0).toUpperCase() }}
              </el-avatar>
              <span class="username">{{ userInfo?.nickname }}</span>
            </div>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">个人中心</el-dropdown-item>
                <el-dropdown-item divided command="logout" style="color: #ef4444;">{{ $t('common.logout') }}</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </template>
      </div>
    </div>
  </header>
</template>

<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { ArrowDown } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

const router = useRouter()
const route = useRoute()
const { t, locale: currentLocale } = useI18n()

// 官网不再存储登录信息，始终显示登录/注册按钮
const isLoggedIn = computed(() => false)
const userInfo = computed(() => null)
const isScrolled = ref(false)
const portalBase = (import.meta as any)?.env?.VITE_APP_PORTAL_URL || 'http://localhost:3001'

const navItems = [
  { path: '/', key: 'home' },
  { path: '/capabilities', key: 'capabilities' },
  { path: '/features', key: 'features' },
  { path: '/pricing', key: 'pricing' },
  { path: '/documentation', key: 'documentation' },
  { path: '/download', key: 'download' },
  { path: '/contact', key: 'contact' }
]

const languages = [
  { value: 'zh-CN', label: '简体中文' },
  { value: 'en-US', label: 'English' },
  { value: 'zh-TW', label: '繁體中文' },
  { value: 'ja-JP', label: '日本語' },
  { value: 'fr-FR', label: 'Français' },
  { value: 'ru-RU', label: 'Русский' }
]

const currentLanguageLabel = computed(() => {
  const lang = languages.find(l => l.value === currentLocale.value)
  return lang?.label || '中文'
})

const handleLanguageChange = (lang: string) => {
  currentLocale.value = lang
  localStorage.setItem('locale', lang)
  ElMessage.success(t('common.success'))
}

const currentPath = computed(() => route.path)

const goHome = () => {
  if (route.path !== '/') {
    router.push('/')
  }
}

const goRoute = (path: string) => {
  if (route.path !== path) {
    router.push(path)
  }
}

const goPortalLogin = () => {
  window.location.href = `${portalBase}/login`
}

const goPortalRegister = () => {
  window.location.href = `${portalBase}/register`
}

const handleUserAction = (_command: string) => {
  // 官网不处理用户态菜单，仅保留兼容占位。
}

const handleScroll = () => {
  isScrolled.value = window.scrollY > 20
}

onMounted(() => {
  window.addEventListener('scroll', handleScroll)
})

onUnmounted(() => {
  window.removeEventListener('scroll', handleScroll)
})
</script>

<style scoped lang="scss">
.header {
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  z-index: 1000;
  background: rgba(255, 255, 255, 0.8);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid rgba(0, 0, 0, 0.05);
  transition: all 0.3s ease;
  height: 72px;

  &.is-scrolled {
    background: rgba(255, 255, 255, 0.95);
    box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05), 0 2px 4px -1px rgba(0, 0, 0, 0.03);
  }

  .header-container {
    max-width: 1440px;
    margin: 0 auto;
    padding: 0 32px;
    height: 100%;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
}

.logo {
  display: flex;
  align-items: center;
  gap: 12px;
  cursor: pointer;
  user-select: none;

  .logo-icon {
    width: 36px;
    height: 36px;
    
    img {
      width: 100%;
      height: 100%;
      object-fit: contain;
    }
  }

  .logo-text {
    display: flex;
    flex-direction: column;
    line-height: 1;

    .brand {
      font-size: 18px;
      font-weight: 700;
      color: #0f172a;
      letter-spacing: -0.02em;
    }

    .tag {
      font-size: 11px;
      color: #64748b;
      font-weight: 500;
      letter-spacing: 0.1em;
    }
  }
}

.nav-menu {
  display: flex;
  align-items: center;
  gap: 32px;

  .nav-item {
    appearance: none;
    background: transparent;
    border: none;
    cursor: pointer;
    color: #475569;
    font-size: 14px;
    font-weight: 500;
    font-family: inherit;
    padding: 8px 0;
    position: relative;
    transition: color 0.2s;

    &:hover {
      color: #0f172a;
    }

    &.active {
      color: #2563eb;
      font-weight: 600;

      &::after {
        content: '';
        position: absolute;
        bottom: 0;
        left: 0;
        width: 100%;
        height: 2px;
        background: #2563eb;
        border-radius: 2px;
      }
    }
  }
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 20px;

  .language-switcher {
    display: flex;
    align-items: center;
    gap: 6px;
    color: #64748b;
    font-size: 14px;
    font-weight: 500;
    cursor: pointer;
    padding: 6px 10px;
    border-radius: 6px;
    transition: background 0.2s;

    &:hover {
      background: rgba(0, 0, 0, 0.04);
      color: #0f172a;
    }

    .arrow-icon {
      font-size: 12px;
      opacity: 0.5;
    }
  }

  .divider {
    width: 1px;
    height: 24px;
    background: #e2e8f0;
  }

  .login-link {
    font-size: 14px;
    font-weight: 600;
    color: #475569;
    transition: color 0.2s;

    &:hover {
      color: #2563eb;
    }
  }

  .register-btn {
    background: #0f172a;
    color: white;
    padding: 8px 20px;
    border-radius: 50px;
    font-size: 14px;
    font-weight: 600;
    border: none;
    transition: all 0.2s;

    &:hover {
      background: #334155;
      transform: translateY(-1px);
      box-shadow: 0 4px 12px rgba(15, 23, 42, 0.15);
    }

    &:active {
      transform: translateY(0);
    }
  }

  .user-profile {
    display: flex;
    align-items: center;
    gap: 10px;
    cursor: pointer;
    padding: 4px;
    border-radius: 50px;
    transition: background 0.2s;

    &:hover {
      background: rgba(0, 0, 0, 0.04);
    }

    .user-avatar {
      background: #2563eb;
      color: white;
      font-weight: 600;
      font-size: 14px;
    }

    .username {
      font-size: 14px;
      font-weight: 500;
      color: #334155;
      max-width: 100px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      margin-right: 8px;
    }
  }
}

@media (max-width: 1024px) {
  .nav-menu {
    display: none;
  }
}
</style>