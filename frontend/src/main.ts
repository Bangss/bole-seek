import { createApp } from 'vue'
import { createRouter, createWebHashHistory } from 'vue-router'
import App from './App.vue'
import Resumes from './Resumes.vue'
import Jobs from './Jobs.vue'
import Applications from './Applications.vue'
import Reviews from './Reviews.vue'
import './style.css'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', redirect: '/resumes' },
    { path: '/resumes', component: Resumes },
    { path: '/jobs', component: Jobs },
    { path: '/applications', component: Applications },
    { path: '/reviews', component: Reviews },
  ],
  scrollBehavior: () => ({ top: 0 }),
})

createApp(App).use(router).mount('#app')
