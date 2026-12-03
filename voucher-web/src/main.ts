// 应用入口：创建 Vue 实例并挂载，同时引入全局样式
import { createApp } from 'vue'
import App from './App.vue'
import './styles/global.css'

createApp(App).mount('#app')
