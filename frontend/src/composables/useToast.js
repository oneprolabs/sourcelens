import { reactive } from 'vue'

const toastState = reactive({
  show: false,
  message: '',
  type: 'info',
  placement: 'top',
  duration: 3000
})

let hideTimer = null
let showTimer = null

const clearTimer = () => {
  if (hideTimer) {
    clearTimeout(hideTimer)
    hideTimer = null
  }
}

const clearShowTimer = () => {
  if (showTimer) {
    clearTimeout(showTimer)
    showTimer = null
  }
}

const showToast = (message, type, duration, { placement = 'top' } = {}) => {
  clearTimer()
  clearShowTimer()

  const display = () => {
    Object.assign(toastState, {
      message,
      type,
      duration,
      placement,
      show: true
    })
    startAutoHide(duration)
    showTimer = null
  }
  if (toastState.show) {
    toastState.show = false
    showTimer = setTimeout(display, 150)
  } else {
    display()
  }
}

const startAutoHide = (duration) => {
  clearTimer()
  hideTimer = setTimeout(() => {
    hide()
  }, duration)
}

const hide = () => {
  clearTimer()
  toastState.show = false
}

export function useToast() {
  return {
    showSuccess: (message, duration = 3000, options) => {
      showToast(message, 'success', duration, options)
    },
    showError: (message, duration = 5000, options) => {
      showToast(message, 'error', duration, options)
    },
    showWarning: (message, duration = 4000) => {
      showToast(message, 'warning', duration)
    },
    showInfo: (message, duration = 3000) => {
      showToast(message, 'info', duration)
    },
    hide,
    state: toastState
  }
}
