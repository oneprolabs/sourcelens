<template>
  <main class="mx-auto flex min-h-screen max-w-lg flex-col justify-center gap-4 px-6">
    <h1 class="text-2xl font-semibold">{{ copy.title }}</h1>
    <p>{{ copy.description }}</p>
    <p v-if="failed" role="alert">{{ copy.failure }}</p>
    <a v-if="destination" :href="destination" rel="noreferrer" class="self-start underline">
      {{ copy.return }}
    </a>
    <button
      v-else
      type="button"
      class="self-start rounded bg-indigo-700 px-4 py-2 text-white disabled:opacity-60"
      :disabled="busy"
      @click="connect"
    >
      {{ copy.allow }}
    </button>
    <RouterLink to="/" class="self-start underline">{{ copy.cancel }}</RouterLink>
  </main>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import api from '@/api'

const route = useRoute()
const { locale } = useI18n()
const busy = ref(false)
const failed = ref(false)
const destination = ref('')
const copy = computed(() =>
  locale.value.startsWith('zh')
    ? {
        title: '将 SourceLens 连接到 ChatGPT',
        description: '允许 ChatGPT 使用当前账号可访问且已启用的助手，提交问题并读取回答。',
        allow: '允许连接',
        return: '返回 ChatGPT',
        failure: '无法连接。请确认账号有可用助手，并从 ChatGPT 重新发起连接。',
        cancel: '返回 SourceLens'
      }
    : {
        title: 'Connect SourceLens to ChatGPT',
        description: 'Allow ChatGPT to use enabled assistants available to your SourceLens account.',
        allow: 'Allow connection',
        return: 'Return to ChatGPT',
        failure: 'Unable to connect. Check that your account has an available assistant and reconnect from ChatGPT.',
        cancel: 'Return to SourceLens'
      }
)

async function connect() {
  const request = route.query.request
  if (typeof request !== 'string' || !/^[0-9a-f-]{36}$/i.test(request)) {
    failed.value = true
    return
  }
  busy.value = true
  failed.value = false
  try {
    const response = await api.post(`/chatgpt/oauth/consent/${request}`, {})
    const target = new URL(response.data.return_url)
    if (target.origin !== 'https://chatgpt.com') throw new Error()
    destination.value = target.href
  } catch {
    failed.value = true
  } finally {
    busy.value = false
  }
}
</script>
