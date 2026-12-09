<template>
  <section class="dc-container dc-page">
    <div class="dc-card" style="padding:24px">
      <h1 class="dc-title">管理中心已独立</h1>
      <p>请通过独立管理入口登录。用户端会话不能调用管理接口。</p>
      <a v-if="adminUrl" :href="adminUrl" class="dc-eyebrow">打开 DataControl Admin</a>
      <p v-else>请向系统管理员获取独立管理端访问地址。</p>
    </div>
  </section>
</template>
<script setup lang="ts">
const adminUrl = import.meta.env.VITE_ADMIN_URL || (import.meta.env.DEV ? 'http://127.0.0.1:5174/' : '')
</script>
