<template>
  <el-container style="min-height: 100vh;">
    <el-header style="display:flex; align-items:center; justify-content:space-between;">
      <div style="font-weight:700;">公告/合同字段抽取</div>
      <div style="opacity:.7; font-size:12px;">Backend: /api → localhost:8002</div>
    </el-header>
    <el-main style="max-width: 1200px; margin: 0 auto; width: 100%;">
      <router-view />
    </el-main>
  </el-container>
</template>
