import { createApp } from 'vue'
import './style.css'
import App from './App.vue'
import router from './router/index.js'
import { i18n } from './i18n.js'
import { saveFrontendError, saveVueError } from './utils/runtimeDebug.js'

const app = createApp(App)

app.config.errorHandler = (error, instance, info) => {
  saveVueError(error, instance, info)
  console.error("[Vue runtime error]", error, info, instance)
}

window.addEventListener("error", (event) => {
  saveFrontendError(event.error || event.message, "", "window.onerror")
  console.error("[Window error]", event.error || event.message)
})

window.addEventListener("unhandledrejection", (event) => {
  saveFrontendError(event.reason, "", "unhandledrejection")
  console.error("[Unhandled promise rejection]", event.reason)
})

app.use(router).use(i18n).mount('#app')
