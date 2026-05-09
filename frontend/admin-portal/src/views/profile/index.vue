<template>
  <div class="app-container">
    <el-row :gutter="20">
      <el-col :span="6">
        <el-card class="box-card">
          <template #header>
            <div class="clearfix text-center">
              <span>个人信息</span>
            </div>
          </template>
          <div class="user-profile-summary">
            <div class="avatar-wrapper">
              <el-avatar :size="100" :src="userInfo.avatar_url">{{ userInfo.nickname?.charAt(0) }}</el-avatar>
            </div>
            <ul class="list-group">
              <li class="list-group-item">
                <el-icon><User /></el-icon> 账户名称
                <div class="pull-right">{{ userInfo.nickname }}</div>
              </li>
              <li class="list-group-item">
                <el-icon><Iphone /></el-icon> 手机号码
                <div class="pull-right">{{ userInfo.phone }}</div>
              </li>
              <li class="list-group-item">
                <el-icon><Message /></el-icon> 电子邮箱
                <div class="pull-right">{{ userInfo.email || '-' }}</div>
              </li>
              <li class="list-group-item">
                <el-icon><Star /></el-icon> 所属角色
                <div class="pull-right">
                  <el-tag v-for="role in userInfo.roles" :key="role" size="small" class="role-tag">{{ role }}</el-tag>
                </div>
              </li>
            </ul>
          </div>
        </el-card>
      </el-col>
      <el-col :span="18">
        <el-card>
          <template #header>
            <div class="clearfix">
              <span>基本资料管理</span>
            </div>
          </template>
          <el-tabs v-model="activeTab">
            <el-tab-pane label="基本设置" name="userinfo">
              <el-form ref="userFormRef" :model="userForm" :rules="rules" label-width="100px">
                <el-form-item label="用户昵称" prop="nickname">
                  <el-input v-model="userForm.nickname" maxlength="30" />
                </el-form-item>
                <el-form-item label="手机号码" prop="phone">
                  <el-input v-model="userForm.phone" maxlength="11" />
                </el-form-item>
                <el-form-item label="邮箱" prop="email">
                  <el-input v-model="userForm.email" maxlength="50" />
                </el-form-item>
                <el-form-item label="头像地址" prop="avatar_url">
                  <el-input v-model="userForm.avatar_url" placeholder="OSS路径或HTTP链接" />
                </el-form-item>
                <el-form-item>
                  <el-button type="primary" :loading="submitLoading" @click="submitUserInfo">保存修改</el-button>
                </el-form-item>
              </el-form>
            </el-tab-pane>
            <el-tab-pane label="详细档案" name="profile">
              <el-form ref="profileFormRef" :model="profileForm" label-width="100px">
                <el-form-item label="真实姓名">
                  <el-input v-model="profileForm.real_name" />
                </el-form-item>
                <el-form-item label="性别">
                  <el-radio-group v-model="profileForm.gender">
                    <el-radio value="male">男</el-radio>
                    <el-radio value="female">女</el-radio>
                    <el-radio value="unknown">保密</el-radio>
                  </el-radio-group>
                </el-form-item>
                <el-form-item label="生日">
                  <el-date-picker
                    v-model="profileForm.birthday"
                    type="date"
                    value-format="YYYY-MM-DD"
                    placeholder="选择日期"
                  />
                </el-form-item>
                <el-form-item label="联系地址">
                  <el-input v-model="profileForm.address" type="textarea" />
                </el-form-item>
                <el-form-item>
                  <el-button type="primary" :loading="submitLoading" @click="submitProfile">保存档案</el-button>
                </el-form-item>
              </el-form>
            </el-tab-pane>
            <el-tab-pane label="安全修改" name="resetPwd">
               <el-form ref="pwdFormRef" :model="pwdForm" :rules="pwdRules" label-width="100px">
                <el-form-item label="旧密码" prop="oldPassword">
                  <el-input v-model="pwdForm.oldPassword" type="password" show-password />
                </el-form-item>
                <el-form-item label="新密码" prop="newPassword">
                  <el-input v-model="pwdForm.newPassword" type="password" show-password />
                </el-form-item>
                <el-form-item label="确认密码" prop="confirmPassword">
                  <el-input v-model="pwdForm.confirmPassword" type="password" show-password />
                </el-form-item>
                <el-form-item>
                  <el-button type="danger" :loading="submitLoading" @click="submitPassword">重置密码</el-button>
                </el-form-item>
              </el-form>
            </el-tab-pane>
          </el-tabs>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { useUserStore } from '@/store'
import { ElMessage } from 'element-plus'
import AuthAPI from '@/api/auth-api'

const userStore = useUserStore()
const userInfo = computed(() => userStore.userInfo)

const activeTab = ref('userinfo')
const submitLoading = ref(false)

// 基本设置表单
const userForm = reactive({
  nickname: '',
  phone: '',
  email: '',
  avatar_url: ''
})

// 详细档案表单
const profileForm = reactive({
  real_name: '',
  gender: 'unknown',
  birthday: '',
  address: ''
})

// 密码表单
const pwdForm = reactive({
  oldPassword: '',
  newPassword: '',
  confirmPassword: ''
})

const rules = {
  nickname: [{ required: true, message: '请输入昵称', trigger: 'blur' }],
  phone: [
    { required: true, message: '请输入手机号', trigger: 'blur' },
    { pattern: /^1[3-9]\d{9}$/, message: '请输入正确的手机号', trigger: 'blur' }
  ]
}

const pwdRules = {
  oldPassword: [{ required: true, message: '请输入旧密码', trigger: 'blur' }],
  newPassword: [{ required: true, message: '请输入新密码', trigger: 'blur' }, { min: 6, message: '密码长度至少6位', trigger: 'blur' }],
  confirmPassword: [
    { required: true, message: '请确认新密码', trigger: 'blur' },
    { validator: (rule: any, value: string, callback: any) => {
      if (value !== pwdForm.newPassword) {
        callback(new Error('两次输入密码不一致'))
      } else {
        callback()
      }
    }, trigger: 'blur' }
  ]
}

onMounted(() => {
  initForms()
})

function initForms() {
  const u = userStore.userInfo
  userForm.nickname = u.nickname || ''
  userForm.phone = u.phone || ''
  userForm.email = u.email || ''
  userForm.avatar_url = u.avatar_url || ''
  
  profileForm.real_name = u.real_name || ''
  profileForm.gender = u.gender || 'unknown'
  profileForm.birthday = u.birthday || ''
  profileForm.address = u.address || ''
}

async function submitUserInfo() {
  submitLoading.value = true
  try {
    await AuthAPI.updateSelfProfile({
      nickname: userForm.nickname,
      phone: userForm.phone,
      email: userForm.email,
      avatar_url: userForm.avatar_url
    })
    ElMessage.success('基本设置已更新')
    await userStore.getUserInfo() // 刷新 Pinia 状态
  } catch (error) {
    console.error('更新失败', error)
  } finally {
    submitLoading.value = false
  }
}

async function submitProfile() {
  submitLoading.value = true
  try {
    await AuthAPI.updateSelfProfile({
      real_name: profileForm.real_name,
      gender: profileForm.gender,
      birthday: profileForm.birthday,
      address: profileForm.address
    })
    ElMessage.success('档案详情已更新')
    await userStore.getUserInfo()
  } catch (error) {
    console.error('更新失败', error)
  } finally {
    submitLoading.value = false
  }
}

async function submitPassword() {
  if (pwdForm.newPassword !== pwdForm.confirmPassword) {
    ElMessage.error('两次输入密码不一致')
    return
  }
  submitLoading.value = true
  try {
    await AuthAPI.updateSelfProfile({
      password: pwdForm.newPassword
    })
    ElMessage.success('密码重置成功')
    pwdForm.oldPassword = ''
    pwdForm.newPassword = ''
    pwdForm.confirmPassword = ''
  } catch (error) {
    console.error('更新失败', error)
  } finally {
    submitLoading.value = false
  }
}
</script>

<style scoped lang="scss">
.app-container {
  padding: 20px;
}

.box-card {
  margin-bottom: 20px;
}

.text-center {
  text-align: center;
}

.user-profile-summary {
  .avatar-wrapper {
    display: flex;
    justify-content: center;
    padding-bottom: 20px;
  }
}

.list-group {
  padding-left: 0;
  margin-bottom: 20px;
  list-style: none;
  border-top: 1px solid #e7eaec;
  
  &-item {
    border-bottom: 1px solid #e7eaec;
    margin-bottom: -1px;
    padding: 11px 0px;
    font-size: 13px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    
    .el-icon {
      margin-right: 5px;
    }
  }
}

.pull-right {
  color: #676a6c;
}

.role-tag {
  margin-left: 5px;
}

.clearfix:before,
.clearfix:after {
  display: table;
  content: "";
}
.clearfix:after {
  clear: both;
}
</style>
