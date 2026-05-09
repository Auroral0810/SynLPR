<template>
  <div class="home">
    <!-- Announcement Bar (Banner) -->
    <Transition name="slide-down">
      <div v-if="activeBanner" class="announcement-bar">
        <div class="container">
          <el-icon><Bell /></el-icon>
          <span class="banner-text">{{ activeBanner.content }}</span>
          <el-icon class="close-btn" @click="closeBanner"><Close /></el-icon>
        </div>
      </div>
    </Transition>

    <!-- Hero Section (Split Layout) -->
    <section class="hero-split-section">
      <div class="hero-split-container">
        <!-- Left: Content Area (Fixed) -->
        <div class="hero-left-content">
          <div v-if="currentSlide" class="content-wrapper">
            <div class="hero-badge animate-fade-in">New Generation LPR</div>
            <h1 class="hero-title animate-slide-up">{{ currentSlide.title }}</h1>
            <p class="hero-description animate-slide-up">
              {{ $t('home.description') }}<br>
              YOLOv11 与 LPRNet 双模型协同，面向高精度端到端车牌识别。
            </p>
            <div class="hero-actions animate-slide-up">
              <a v-if="currentSlide.link_url" :href="currentSlide.link_url" class="btn btn-primary">
                了解更多 <el-icon class="icon"><Right /></el-icon>
              </a>
              <button v-else class="btn btn-primary" @click="goPortalRegister">
                {{ $t('home.getStarted') }}
                <el-icon class="icon"><Right /></el-icon>
              </button>
              <button class="btn btn-secondary" @click="$router.push('/contact')">
                {{ $t('home.consultation') }}
              </button>
            </div>
            
            <div class="hero-stats animate-fade-in">
              <div class="stat-item">
                <span class="num">99.9%</span>
                <span class="label">识别准确率</span>
              </div>
              <div class="divider"></div>
              <div class="stat-item">
                <span class="num">&lt;50ms</span>
                <span class="label">响应速度</span>
              </div>
              <div class="divider"></div>
              <div class="stat-item">
                <span class="num">24/7</span>
                <span class="label">全天候支持</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Right: Visual Area (Carousel) -->
        <div class="hero-right-visual">
          <el-carousel 
            v-if="carousels.length > 0" 
            height="100%" 
            arrow="always" 
            :interval="6000"
            indicator-position="outside"
            @change="handleCarouselChange"
          >
            <el-carousel-item v-for="item in carousels" :key="item.id">
              <div class="carousel-image-wrapper">
                <div class="carousel-img" :style="{ backgroundImage: `url(${item.image_url})` }"></div>
                <div class="visual-overlay"></div>
              </div>
            </el-carousel-item>
          </el-carousel>
          <!-- Fallback if no carousels -->
          <div v-else class="fallback-visual">
            <div class="fallback-img"></div>
            <div class="visual-overlay"></div>
          </div>
        </div>
      </div>
    </section>

    <!-- Announcement Popup (Dialog) -->
    <el-dialog
      v-model="popupVisible"
      :title="activePopup?.title"
      width="500px"
      center
      destroy-on-close
      class="announcement-dialog"
    >
      <div v-if="activePopup" class="popup-content">
        <div class="popup-icon">
          <el-icon size="48" color="#2563eb"><BellFilled /></el-icon>
        </div>
        <p class="content-text">{{ activePopup.content }}</p>
      </div>
      <template #footer>
        <span class="dialog-footer">
          <el-button type="primary" class="w-full" @click="popupVisible = false">
            确 定
          </el-button>
        </span>
      </template>
    </el-dialog>

    <!-- Demo Section (Dashboard Preview) -->
    <section class="demo-section">
      <div class="container">
        <div class="demo-dashboard">
          <div class="dashboard-header">
            <div class="traffic-lights">
              <span class="dot red"></span>
              <span class="dot yellow"></span>
              <span class="dot green"></span>
            </div>
            <div class="address-bar">synlpr.demo/app</div>
          </div>
          <div class="dashboard-body">
            <div class="panel upload-panel">
              <div class="panel-title">
                <el-icon><Camera /></el-icon> 图像采集
              </div>
              <div class="image-preview">
                <!-- 模拟车辆图片 -->
                <div class="car-scene">
                  <div class="license-plate-overlay">
                    <span class="plate-text">京A·88888</span>
                    <div class="confidence-tag">99.8%</div>
                  </div>
                </div>
              </div>
              <div class="upload-actions">
                <div class="action-btn active"><el-icon><Picture /></el-icon> 上传图片</div>
                <div class="action-btn"><el-icon><VideoCamera /></el-icon> 视频流</div>
              </div>
            </div>
            <div class="panel result-panel">
              <div class="panel-title">
                <el-icon><DataAnalysis /></el-icon> 分析结果
              </div>
              <div class="result-list">
                <div class="result-row">
                  <span class="label">车牌号码</span>
                  <span class="value highlight">京A·88888</span>
                </div>
                <div class="result-row">
                  <span class="label">车牌颜色</span>
                  <span class="value">蓝色 <span class="color-dot blue"></span></span>
                </div>
                <div class="result-row">
                  <span class="label">置信度</span>
                  <span class="value">0.9982</span>
                </div>
                <div class="result-row">
                  <span class="label">车辆类型</span>
                  <span class="value">小型汽车</span>
                </div>
                
                <div class="json-preview">
<pre>{
  "plate": "京A·88888",
  "color": "blue",
  "confidence": 0.9982,
  "rect": [245, 380, 120, 45]
}</pre>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- Features Section -->
    <section class="features">
      <div class="container">
        <div class="section-header">
          <h2 class="section-title">{{ $t('home.features.title') }}</h2>
          <p class="section-subtitle">专为复杂场景打造的下一代车牌识别引擎</p>
        </div>
        
        <div class="features-grid">
          <div class="feature-card">
            <div class="icon-wrapper blue">
              <el-icon><Aim /></el-icon>
            </div>
            <h3>{{ $t('home.features.accurate') }}</h3>
            <p>基于最新的 YOLOv11 架构，我们在数百万张车牌数据上进行了微调，确保在各种角度下都能精准捕获。</p>
          </div>
          
          <div class="feature-card">
            <div class="icon-wrapper purple">
              <el-icon><Connection /></el-icon>
            </div>
            <h3>{{ $t('home.features.lighting') }}</h3>
            <p>检测与识别分工协作：先精确定位车牌区域，再进行序列解码，整体准确率与复杂场景稳定性同步提升。</p>
          </div>
          
          <div class="feature-card">
            <div class="icon-wrapper green">
              <el-icon><Lightning /></el-icon>
            </div>
            <h3>高性能推理</h3>
            <p>深度优化的推理引擎，支持 TensorRT 加速，单张图片处理延迟低于 50ms，满足实时业务需求。</p>
          </div>

          <div class="feature-card">
            <div class="icon-wrapper orange">
              <el-icon><Monitor /></el-icon>
            </div>
            <h3>多端支持</h3>
            <p>提供 Web API、Windows/Linux SDK 以及移动端 SDK，轻松集成到您的现有业务系统中。</p>
          </div>

           <div class="feature-card">
            <div class="icon-wrapper red">
              <el-icon><Lock /></el-icon>
            </div>
            <h3>安全可靠</h3>
            <p>企业级数据加密传输，支持私有化部署，确保您的数据安全与隐私合规。</p>
          </div>

           <div class="feature-card">
            <div class="icon-wrapper cyan">
              <el-icon><DataLine /></el-icon>
            </div>
            <h3>数据洞察</h3>
            <p>内置强大的统计分析仪表盘，实时监控识别流量、成功率与业务趋势。</p>
          </div>
        </div>
      </div>
    </section>

    <!-- CTA Section -->
    <section class="cta-section">
      <div class="container">
        <div class="cta-box">
          <div class="cta-content">
            <h2>准备好开始了吗？</h2>
            <p>立即注册体验免费额度，或联系我们获取企业级解决方案。</p>
          </div>
          <div class="cta-actions">
            <button class="btn btn-white" @click="goPortalRegister">免费试用</button>
            <button class="btn btn-outline-white" @click="$router.push('/contact')">联系销售</button>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { 
  Right, Camera, Picture, VideoCamera, DataAnalysis, 
  Aim, Connection, Lightning, Monitor, Lock, DataLine, 
  Bell, Close, BellFilled 
} from '@element-plus/icons-vue'
import { useWebsiteStore } from '@/store/website'
import type { Announcement, Carousel } from '@/types/website'

const portalBase = (import.meta as any)?.env?.VITE_APP_PORTAL_URL || 'http://localhost:3001'
const goPortalRegister = () => {
  window.location.href = `${portalBase}/register`
}

const websiteStore = useWebsiteStore()
const { carousels, announcements } = storeToRefs(websiteStore)

// 轮播图当前索引
const activeIndex = ref(0)
const handleCarouselChange = (index: number) => {
  activeIndex.value = index
}

// 当前显示的轮播图内容
const currentSlide = computed(() => {
  if (carousels.value.length > 0) {
    return carousels.value[activeIndex.value]
  }
  // 如果没有轮播图，返回一个默认对象以支持静态展示
  return {
    title: '智能感知，精准识别',
    image_url: '',
    link_url: ''
  } as Carousel
})

// 公告处理逻辑
const activeBanner = ref<Announcement | null>(null)
const activePopup = ref<Announcement | null>(null)
const popupVisible = ref(false)

// 监听公告列表变化
watch(announcements, (newList) => {
  if (newList.length > 0) {
    // 寻找 Banner 公告
    activeBanner.value = newList.find(a => a.display_position === 'banner' && a.is_enabled) || null
    
    // 寻找最近的一个 Popup 公告
    const popup = newList.find(a => a.display_position === 'popup' && a.is_enabled)
    if (popup) {
      // 简单的去重展示逻辑：同一个 ID 的弹窗在当前会话只显示一次
      const shownIds = sessionStorage.getItem('shown_popup_ids') || ''
      if (!shownIds.includes(popup.id.toString())) {
        activePopup.value = popup
        popupVisible.value = true
        sessionStorage.setItem('shown_popup_ids', (shownIds ? shownIds + ',' : '') + popup.id)
      }
    }
  }
}, { immediate: true })

const closeBanner = () => {
  activeBanner.value = null
}
</script>

<style scoped lang="scss">
.home {
  width: 100%;
  overflow-x: hidden;
  background: #f8fafc;
}

.container {
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 24px;
}

/* --- Announcement Bar --- */
.announcement-bar {
  background: linear-gradient(90deg, #2563eb, #3b82f6);
  color: white;
  padding: 12px 0;
  font-size: 14px;
  font-weight: 500;
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  z-index: 2000;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
  
  .container {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 12px;
    position: relative;
  }

  .banner-text {
    letter-spacing: 0.5px;
  }

  .close-btn {
    position: absolute;
    right: 24px;
    cursor: pointer;
    font-size: 18px;
    transition: transform 0.2s;
    &:hover { transform: scale(1.1); }
  }
}

/* --- Hero Split Layout --- */
.hero-split-section {
  position: relative;
  height: 800px;
  background: #0f172a;
  overflow: hidden;
  margin-top: -64px; /* Offset for header if needed, adjust accordingly */
  padding-top: 64px;
}

.hero-split-container {
  display: flex;
  height: 100%;
  width: 100%;
}

.hero-left-content {
  flex: 0 0 45%;
  background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
  display: flex;
  align-items: center;
  justify-content: flex-end;
  padding-right: 60px;
  position: relative;
  z-index: 10;
  color: white;

  .content-wrapper {
    max-width: 540px;
  }

  .hero-badge {
    display: inline-block;
    padding: 6px 16px;
    background: rgba(37, 99, 235, 0.2);
    border: 1px solid rgba(37, 99, 235, 0.3);
    color: #60a5fa;
    border-radius: 4px;
    font-size: 14px;
    font-weight: 600;
    margin-bottom: 24px;
    text-transform: uppercase;
    letter-spacing: 2px;
  }

  .hero-title {
    font-size: 56px;
    font-weight: 800;
    line-height: 1.1;
    margin-bottom: 24px;
    letter-spacing: -1px;
    background: linear-gradient(to right, #fff, #94a3b8);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
  }

  .hero-description {
    font-size: 18px;
    color: #94a3b8;
    line-height: 1.6;
    margin-bottom: 40px;
  }

  .hero-actions {
    display: flex;
    gap: 16px;
    margin-bottom: 60px;
  }

  .hero-stats {
    display: flex;
    align-items: center;
    gap: 32px;
    padding-top: 40px;
    border-top: 1px solid rgba(255, 255, 255, 0.1);
    
    .divider {
      width: 1px;
      height: 30px;
      background: rgba(255, 255, 255, 0.1);
    }

    .stat-item {
      .num {
        display: block;
        font-size: 24px;
        font-weight: 700;
        color: white;
      }
      .label {
        font-size: 13px;
        color: #64748b;
      }
    }
  }
}

.hero-right-visual {
  flex: 1;
  position: relative;
  background: #020617;

  :deep(.el-carousel) {
    height: 100%;
  }

  .carousel-image-wrapper {
    width: 100%;
    height: 100%;
    position: relative;
    
    .carousel-img {
      width: 100%;
      height: 100%;
      background-size: cover;
      background-position: center;
      transition: transform 6s ease-out;
    }

    .visual-overlay {
      position: absolute;
      top: 0;
      left: 0;
      width: 100%;
      height: 100%;
      /* Shadow from left to integrate with content area */
      background: linear-gradient(90deg, #0f172a 0%, transparent 20%, rgba(15, 23, 42, 0.3) 100%);
    }
  }
}

/* Animation triggers when carousel changes */
:deep(.is-active) .carousel-img {
  transform: scale(1.1);
}

/* --- Announcement Dialog --- */
.announcement-dialog {
  :deep(.el-dialog__header) {
    padding-top: 30px;
    .el-dialog__title { font-weight: 700; color: #1e293b; }
  }
  
  .popup-content {
    text-align: center;
    padding: 10px 0;
    
    .popup-icon {
      margin-bottom: 20px;
      animation: pulse 2s infinite;
    }
    
    .content-text {
      font-size: 16px;
      color: #475569;
      line-height: 1.6;
    }
  }
}

/* --- Common Components (Buttons) --- */
.btn {
  padding: 14px 28px;
  border-radius: 8px;
  font-size: 16px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 10px;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  text-decoration: none;
  cursor: pointer;
  border: none;

  &.btn-primary {
    background: #2563eb;
    color: white;
    &:hover {
      background: #1d4ed8;
      transform: translateY(-2px);
      box-shadow: 0 4px 20px rgba(37, 99, 235, 0.4);
    }
  }

  &.btn-secondary {
    background: rgba(255, 255, 255, 0.1);
    color: white;
    backdrop-filter: blur(8px);
    border: 1px solid rgba(255, 255, 255, 0.1);
    &:hover {
      background: rgba(255, 255, 255, 0.2);
      transform: translateY(-2px);
    }
  }

  &.btn-white {
    background: white;
    color: #2563eb;
    &:hover { background: #f1f5f9; }
  }

  &.btn-outline-white {
    background: transparent;
    border: 1px solid rgba(255, 255, 255, 0.3);
    color: white;
    &:hover { background: rgba(255, 255, 255, 0.1); }
  }
}

/* Animations */
@keyframes pulse {
  0% { transform: scale(1); opacity: 0.8; }
  50% { transform: scale(1.05); opacity: 1; }
  100% { transform: scale(1); opacity: 0.8; }
}

.animate-fade-in {
  animation: fadeIn 1s ease-out;
}

.animate-slide-up {
  animation: slideUp 0.8s ease-out both;
}

@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

@keyframes slideUp {
  from { opacity: 0; transform: translateY(30px); }
  to { opacity: 1; transform: translateY(0); }
}

/* --- Responsive Adjustments --- */
@media (max-width: 1100px) {
  .hero-left-content {
    flex: 0 0 50%;
    padding-right: 40px;
    .hero-title { font-size: 44px; }
  }
}

@media (max-width: 768px) {
  .hero-split-container {
    flex-direction: column;
  }
  .hero-left-content {
    padding: 60px 24px;
    justify-content: center;
    text-align: center;
    .hero-actions { justify-content: center; }
    .hero-stats { justify-content: center; }
  }
  .hero-right-visual {
    height: 400px;
  }
  .hero-split-section {
    height: auto;
  }
}

/* --- Keeping other sections from original file --- */
.demo-section {
  margin-top: -100px;
  position: relative;
  z-index: 20;
  padding-bottom: 80px;

  .demo-dashboard {
    background: #1e293b;
    border-radius: 16px;
    box-shadow: 0 20px 50px -12px rgba(0, 0, 0, 0.5);
    overflow: hidden;
    border: 1px solid rgba(255, 255, 255, 0.1);
    max-width: 1000px;
    margin: 0 auto;

    .dashboard-header {
      background: #0f172a;
      padding: 12px 20px;
      display: flex;
      align-items: center;
      border-bottom: 1px solid rgba(255, 255, 255, 0.05);

      .traffic-lights {
        display: flex;
        gap: 8px;
        margin-right: 20px;

        .dot {
          width: 12px;
          height: 12px;
          border-radius: 50%;
          &.red { background: #ef4444; }
          &.yellow { background: #f59e0b; }
          &.green { background: #22c55e; }
        }
      }

      .address-bar {
        background: rgba(255, 255, 255, 0.05);
        color: #94a3b8;
        font-size: 13px;
        padding: 4px 16px;
        border-radius: 4px;
        flex: 1;
        text-align: center;
        font-family: monospace;
      }
    }

    .dashboard-body {
      display: grid;
      grid-template-columns: 1.5fr 1fr;
      height: 500px;

      .panel {
        padding: 24px;
        
        .panel-title {
          color: #e2e8f0;
          font-weight: 600;
          margin-bottom: 16px;
          display: flex;
          align-items: center;
          gap: 8px;
          font-size: 15px;

          .el-icon {
            color: #3b82f6;
          }
        }
      }

      .upload-panel {
        border-right: 1px solid rgba(255, 255, 255, 0.05);
        display: flex;
        flex-direction: column;

        .image-preview {
          flex: 1;
          background: #0f172a;
          border-radius: 8px;
          margin-bottom: 20px;
          position: relative;
          overflow: hidden;
          background-image: url('https://images.unsplash.com/photo-1568605117036-5fe5e7bab0b7?ixlib=rb-1.2.1&auto=format&fit=crop&w=1000&q=80');
          background-size: cover;
          background-position: center;

          .car-scene {
            width: 100%;
            height: 100%;
            position: relative;
          }

          .license-plate-overlay {
            position: absolute;
            top: 60%;
            left: 50%;
            transform: translate(-50%, -50%);
            border: 2px solid #22c55e;
            padding: 4px 12px;
            background: rgba(34, 197, 94, 0.2);
            border-radius: 4px;
            color: white;
            font-weight: bold;
            display: flex;
            align-items: center;
            gap: 8px;
            box-shadow: 0 0 20px rgba(34, 197, 94, 0.4);

            .confidence-tag {
              font-size: 10px;
              background: #22c55e;
              color: black;
              padding: 1px 4px;
              border-radius: 2px;
            }
          }
        }

        .upload-actions {
          display: flex;
          gap: 12px;

          .action-btn {
            background: rgba(255, 255, 255, 0.05);
            color: #94a3b8;
            padding: 10px 20px;
            border-radius: 8px;
            font-size: 14px;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 8px;
            transition: all 0.2s;

            &:hover {
              background: rgba(255, 255, 255, 0.1);
              color: white;
            }

            &.active {
              background: #2563eb;
              color: white;
            }
          }
        }
      }

      .result-panel {
        background: #0f172a;

        .result-list {
          display: flex;
          flex-direction: column;
          gap: 16px;
        }

        .result-row {
          display: flex;
          justify-content: space-between;
          align-items: center;
          padding-bottom: 12px;
          border-bottom: 1px solid rgba(255, 255, 255, 0.05);

          .label {
            color: #94a3b8;
            font-size: 14px;
          }

          .value {
            color: #e2e8f0;
            font-weight: 500;
            display: flex;
            align-items: center;
            gap: 6px;

            &.highlight {
              color: #22c55e;
              font-size: 18px;
              font-weight: bold;
              font-family: monospace;
            }
          }

          .color-dot {
            width: 10px;
            height: 10px;
            border-radius: 50%;
            &.blue { background: #3b82f6; }
          }
        }

        .json-preview {
          margin-top: 20px;
          background: #1e293b;
          padding: 16px;
          border-radius: 8px;
          
          pre {
            color: #a5b4fc;
            font-family: monospace;
            font-size: 12px;
            margin: 0;
            white-space: pre-wrap;
          }
        }
      }
    }
  }
}

.features {
  padding: 100px 0;
  background: white;

  .section-header {
    text-align: center;
    max-width: 600px;
    margin: 0 auto 64px;

    .section-title {
      font-size: 36px;
      font-weight: 700;
      color: #0f172a;
      margin-bottom: 16px;
    }

    .section-subtitle {
      font-size: 18px;
      color: #64748b;
    }
  }

  .features-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
    gap: 40px;
  }

  .feature-card {
    padding: 32px;
    border-radius: 16px;
    background: white;
    border: 1px solid #f1f5f9;
    transition: all 0.3s ease;

    &:hover {
      transform: translateY(-5px);
      box-shadow: 0 10px 30px rgba(0, 0, 0, 0.05);
      border-color: #e2e8f0;
    }

    .icon-wrapper {
      width: 56px;
      height: 56px;
      border-radius: 12px;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 24px;
      margin-bottom: 24px;

      &.blue { background: #eff6ff; color: #2563eb; }
      &.purple { background: #f3e8ff; color: #9333ea; }
      &.green { background: #f0fdf4; color: #16a34a; }
      &.orange { background: #fff7ed; color: #ea580c; }
      &.red { background: #fef2f2; color: #dc2626; }
      &.cyan { background: #ecfeff; color: #0891b2; }
    }

    h3 {
      font-size: 20px;
      font-weight: 600;
      color: #0f172a;
      margin-bottom: 12px;
    }

    p {
      color: #64748b;
      line-height: 1.6;
    }
  }
}

/* CTA Section */
.cta-section {
  padding: 100px 0;
  background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
  color: white;

  .cta-box {
    display: flex;
    justify-content: space-between;
    align-items: center;
    
    .cta-content {
      h2 {
        font-size: 32px;
        font-weight: 700;
        margin-bottom: 12px;
      }
      p {
        color: #94a3b8;
        font-size: 18px;
      }
    }

    .cta-actions {
      display: flex;
      gap: 16px;
    }
  }
}

@media (max-width: 1024px) {
  .hero {
    .hero-title {
      font-size: 42px;
    }
  }
  
  .demo-dashboard .dashboard-body {
    grid-template-columns: 1fr;
    height: auto;

    .upload-panel {
      border-right: none;
      border-bottom: 1px solid rgba(255, 255, 255, 0.05);
      height: 400px;
    }
  }
}

@media (max-width: 768px) {
  .hero-stats {
    flex-wrap: wrap;
    gap: 16px;
    justify-content: center;
    
    .divider { display: none; }
    .stat-item { flex: 1 1 30%; }
  }

  .cta-box {
    flex-direction: column;
    text-align: center;
    gap: 32px;
    
    .cta-actions {
      width: 100%;
      flex-direction: column;
      
      .btn {
        width: 100%;
        justify-content: center;
      }
    }
  }
}
</style>