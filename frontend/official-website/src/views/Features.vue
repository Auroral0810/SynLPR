<template>
  <div class="features-page">
    <div class="page-header">
      <div class="header-bg"></div>
      <div class="header-content">
        <h1>{{ $t('features.title') }}</h1>
        <p>探索下一代车牌识别技术的核心能力</p>
      </div>
    </div>

    <div class="page-container">
      <section class="features-list">
        <div class="feature-item">
          <div class="feature-visual">
            <div class="visual-card image-wrapper">
              <img :src="imgEnhancement" alt="双模型协同示意" class="feature-img">
            </div>
          </div>
          <div class="feature-content">
            <div class="icon-box purple">
              <el-icon><MagicStick /></el-icon>
            </div>
            <h2>{{ $t('features.enhancement.title') }}</h2>
            <p>{{ $t('features.enhancement.desc') }}</p>
            <ul class="feature-points">
              <li>
                <strong>YOLOv11 检测定位</strong>
                <span>在高分辨率输入上稳定框选车牌区域，为后续识别提供几何先验。</span>
              </li>
              <li>
                <strong>LPRNet 序列识别</strong>
                <span>对裁剪、矫正后的车牌图像进行字符级解码，输出完整号牌与置信度。</span>
              </li>
              <li>
                <strong>端到端协同</strong>
                <span>两阶段结果一致性校验与后处理，降低漏检、误检对最终业务的影响。</span>
              </li>
            </ul>
          </div>
        </div>

        <div class="feature-item reverse">
          <div class="feature-visual">
            <div class="visual-card image-wrapper">
              <img :src="imgDetection" alt="精准检测" class="feature-img">
            </div>
          </div>
          <div class="feature-content">
            <div class="icon-box blue">
              <el-icon><Aim /></el-icon>
            </div>
            <h2>{{ $t('features.detection.title') }}</h2>
            <p>{{ $t('features.detection.desc') }}</p>
            <ul class="feature-points">
              <li>
                <strong>YOLOv11 架构</strong>
                <span>最新的目标检测模型，兼顾速度与精度。</span>
              </li>
              <li>
                <strong>全种类支持</strong>
                <span>支持蓝牌、黄牌、绿牌、黑牌及特种车牌。</span>
              </li>
              <li>
                <strong>毫秒级响应</strong>
                <span>端到端处理延迟低于 50ms，满足高速抓拍需求。</span>
              </li>
            </ul>
          </div>
        </div>

        <div class="feature-item">
          <div class="feature-visual">
            <div class="visual-card image-wrapper">
              <img :src="imgScenarios" alt="多场景适应" class="feature-img">
            </div>
          </div>
          <div class="feature-content">
            <div class="icon-box green">
              <el-icon><Monitor /></el-icon>
            </div>
            <h2>{{ $t('features.recognition.title') }}</h2>
            <p>{{ $t('features.recognition.desc') }}</p>
            <ul class="feature-points">
              <li>
                <strong>全天候适应</strong>
                <span>针对不同天气与时段采集的路侧、卡口图像保持稳定的检出与识别表现。</span>
              </li>
              <li>
                <strong>复杂场景鲁棒性</strong>
                <span>针对倾斜、模糊、遮挡等常见干扰进行了专项优化。</span>
              </li>
            </ul>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { MagicStick, Aim, Monitor } from '@element-plus/icons-vue'
import imgEnhancement from '@/assets/images/图像增强.png'
import imgDetection from '@/assets/images/精准检测.jpeg'
import imgScenarios from '@/assets/images/多场景适应.png'
</script>

<style scoped lang="scss">
.features-page {
  min-height: 100vh;
  background: white;
  padding-top: 72px;
}

.page-header {
  background: #0f172a;
  color: white;
  padding: 80px 24px 100px;
  text-align: center;
  position: relative;
  overflow: hidden;

  .header-bg {
    position: absolute;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    background: radial-gradient(circle at 80% 20%, #1e293b 0%, #0f172a 100%);
    z-index: 1;
  }

  .header-content {
    position: relative;
    z-index: 2;
    max-width: 800px;
    margin: 0 auto;

    h1 {
      font-size: 48px;
      font-weight: 800;
      margin-bottom: 16px;
    }

    p {
      font-size: 20px;
      color: #94a3b8;
    }
  }
}

.page-container {
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 24px 100px;
}

.features-list {
  display: flex;
  flex-direction: column;
  gap: 120px;
  margin-top: 80px;

  .feature-item {
    display: flex;
    align-items: center;
    gap: 80px;

    &.reverse {
      flex-direction: row-reverse;
    }

    .feature-visual {
      flex: 1;
      
      .visual-card {
        aspect-ratio: 4/3;
        background: #f1f5f9;
        border-radius: 24px;
        position: relative;
        overflow: hidden;
        box-shadow: 0 20px 40px -10px rgba(0, 0, 0, 0.1);
        
        &.image-wrapper {
          background: #f8fafc;
          display: flex;
          align-items: center;
          justify-content: center;
          border: 1px solid #e2e8f0;
          
          .feature-img {
            width: 100%;
            height: 100%;
            object-fit: cover;
            transition: transform 0.5s ease;
          }

          &:hover .feature-img {
            transform: scale(1.05);
          }
        }
      }
    }

    .feature-content {
      flex: 1;

      .icon-box {
        width: 48px;
        height: 48px;
        border-radius: 12px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 24px;
        margin-bottom: 24px;

        &.purple { background: #f3e8ff; color: #9333ea; }
        &.blue { background: #eff6ff; color: #2563eb; }
        &.green { background: #f0fdf4; color: #16a34a; }
      }

      h2 {
        font-size: 32px;
        font-weight: 700;
        color: #0f172a;
        margin-bottom: 16px;
      }

      p {
        font-size: 18px;
        color: #64748b;
        line-height: 1.6;
        margin-bottom: 32px;
      }

      .feature-points {
        list-style: none;
        
        li {
          margin-bottom: 24px;
          
          strong {
            display: block;
            color: #0f172a;
            font-size: 16px;
            margin-bottom: 4px;
          }
          
          span {
            color: #64748b;
            font-size: 15px;
            line-height: 1.5;
          }
        }
      }
    }
  }
}

@media (max-width: 768px) {
  .features-list {
    gap: 60px;
    
    .feature-item {
      flex-direction: column !important;
      gap: 32px;
    }
  }
}
</style>