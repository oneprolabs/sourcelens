<template>
  <div class="public-page" :lang="labels.lang">
    <a class="skip" href="#page-content">{{ labels.skip }}</a>
    <header>
      <div class="wrap header-line">
        <a class="brand" href="/">
          <img
            src="/brand/logo_transparent.png"
            width="24"
            height="24"
            alt=""
          />
          SourceLens
        </a>
        <nav class="navigation" :aria-label="labels.navigation">
          <a
            v-for="(name, key) in labels.pages"
            :key="key"
            :href="pageUrl(key, language)"
            :aria-current="key === page ? 'page' : undefined"
          >
            {{ name }}
          </a>
        </nav>
        <nav class="languages" :aria-label="labels.language">
          <a
            v-for="(edition, key) in translations"
            :key="key"
            :href="pageUrl(page, key)"
            :lang="edition.lang"
            :hreflang="edition.lang"
            :aria-current="key === language ? 'true' : undefined"
          >
            {{ edition.name }}
          </a>
        </nav>
      </div>
    </header>
    <main id="page-content" tabindex="-1">
      <div class="hero">
        <div class="wrap">
          <p class="eyebrow">
            SourceLens <span class="badge">{{ labels.draft }}</span>
          </p>
          <h1>{{ labels.pages[page] }}</h1>
          <p>{{ intro }}</p>
        </div>
      </div>
      <div class="wrap layout">
        <nav class="toc" :aria-label="labels.contents">
          <strong>{{ labels.contents }}</strong>
          <ul>
            <li v-for="section in sections" :key="section.id">
              <a :href="'#' + section.id">{{ section.title }}</a>
            </li>
          </ul>
        </nav>
        <article>
          <section
            v-for="section in sections"
            :key="section.id"
            :aria-labelledby="section.id"
          >
            <h2 :id="section.id">{{ section.title }}</h2>
            <div class="copy" v-html="section.html"></div>
          </section>
        </article>
      </div>
    </main>
    <footer>
      <div class="wrap footer-line">
        <span>{{ labels.notice }}</span>
        <a href="/">{{ labels.back }}</a>
      </div>
    </footer>
  </div>
</template>

<script setup>
import { marked } from 'marked'
import { computed, onBeforeUnmount, watchEffect } from 'vue'
import { useRoute } from 'vue-router'

import { sanitizeHtml } from '@/utils/sanitize'
import privacyEn from './copy/privacy.en.md?raw'
import privacyZh from './copy/privacy.zh.md?raw'
import supportEn from './copy/support.en.md?raw'
import supportZh from './copy/support.zh.md?raw'
import termsEn from './copy/terms.en.md?raw'
import termsZh from './copy/terms.zh.md?raw'

const props = defineProps({
  page: { type: String, required: true }
})

const translations = {
  en: {
    name: 'English',
    lang: 'en',
    pages: {
      support: 'Support',
      privacy: 'Privacy Policy',
      terms: 'Terms of Service'
    },
    skip: 'Skip to content',
    navigation: 'Document navigation',
    language: 'Page language',
    contents: 'On this page',
    draft: 'Review draft',
    notice: 'SourceLens · Review draft, not in force',
    back: 'Back to SourceLens'
  },
  zh: {
    name: '简体中文',
    lang: 'zh-Hans',
    pages: { support: '客服与帮助', privacy: '隐私政策', terms: '服务条款' },
    skip: '跳转到正文',
    navigation: '文档导航',
    language: '页面语言',
    contents: '本页内容',
    draft: '内部审阅草稿',
    notice: 'SourceLens · 内部审阅草稿，未生效',
    back: '返回 SourceLens'
  }
}

const copy = {
  en: { support: supportEn, privacy: privacyEn, terms: termsEn },
  zh: { support: supportZh, privacy: privacyZh, terms: termsZh }
}
const route = useRoute()
const language = computed(() => (route.query.lang === 'zh' ? 'zh' : 'en'))
const labels = computed(() => translations[language.value])

function pageUrl(page, lang) {
  return `/${page}${lang === 'zh' ? '?lang=zh' : ''}`
}

const parts = computed(() => copy[language.value][props.page].split(/^## /m))
const intro = computed(() => parts.value[0].trim())
const sections = computed(() =>
  parts.value.slice(1).map((part, index) => {
    const end = part.indexOf('\n')
    return {
      id: `section-${index + 1}`,
      title: part.slice(0, end),
      html: sanitizeHtml(marked.parse(part.slice(end + 1), { async: false }))
    }
  })
)

const previousLang = document.documentElement.lang
const previousTitle = document.title
const robots = document.createElement('meta')
robots.name = 'robots'
robots.content = 'noindex, nofollow'
document.head.append(robots)

watchEffect(() => {
  document.documentElement.lang = labels.value.lang
  document.title = `${labels.value.pages[props.page]} | SourceLens`
})

onBeforeUnmount(() => {
  document.documentElement.lang = previousLang
  document.title = previousTitle
  robots.remove()
})
</script>

<style scoped src="./public-page.css"></style>
