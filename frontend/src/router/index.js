import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/store/user'
import { adminRoutes } from '@/admin/routes'
import {
  getLandingPath,
  getProtectedRouteRedirect
} from '@/utils/platformAccess'
import { prepareWorkspaceEntry } from '@/utils/workspaceNavigation'

// The review copy must stay out of the default release build until approved.
const publicPagePreviews =
  import.meta.env.DEV || import.meta.env.MODE === 'public-pages-preview'
    ? ['support', 'privacy', 'terms'].map((page) => ({
        path: `/${page}`,
        component: () => import('@/pages/public/PublicPage.vue'),
        props: { page },
        meta: { allowAnonymous: true, publicPagePreview: true }
      }))
    : []

const routes = [
  ...publicPagePreviews,
  {
    path: '/',
    name: 'Home',
    component: () => import('@/pages/Home.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/pages/Auth.vue'),
    meta: { requiresGuest: true }
  },
  {
    path: '/chatgpt/connect',
    name: 'ChatGPTConnect',
    component: () => import('@/pages/ChatGPTConnect.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/auth/oauth/error',
    redirect: { name: 'Login', query: { oauthFailed: '1' } }
  },
  {
    path: '/reset-password/:uid/:token',
    name: 'ResetPassword',
    component: () => import('@/pages/ResetPassword.vue'),
    meta: { requiresGuest: true }
  },
  {
    path: '/accept-invitation',
    name: 'AcceptInvitation',
    component: () => import('@/pages/ResetPassword.vue'),
    props: { invitation: true },
    meta: { allowAnonymous: true }
  },
  {
    path: '/dashboard',
    name: 'Dashboard',
    component: () => import('@/pages/Dashboard.vue'),
    meta: { requiresAuth: true, requiredFeature: 'workspace' }
  },
  {
    path: '/settings',
    redirect: '/dashboard'
  },
  {
    path: '/settings/profile',
    redirect: '/dashboard'
  },
  {
    path: '/llm',
    redirect: '/management/llm/stats'
  },
  {
    path: '/llm/stats',
    redirect: '/management/llm/stats'
  },
  {
    path: '/llm/usage',
    redirect: '/management/llm/usage'
  },
  {
    path: '/llm/config',
    redirect: '/management/llm/config'
  },
  {
    path: '/llm/:pathMatch(.*)*',
    redirect: '/management/llm/stats'
  },
  {
    path: '/task-management',
    redirect: '/management/task-management/list'
  },
  {
    path: '/task-management/list',
    redirect: '/management/task-management/list'
  },
  {
    path: '/task-management/stats',
    redirect: '/management/task-management/stats'
  },
  {
    path: '/task-management/settings',
    redirect: '/management/task-management/settings'
  },
  {
    path: '/task-management/:pathMatch(.*)*',
    redirect: '/management/task-management/list'
  },
  {
    path: '/lens/reports',
    name: 'LensReports',
    component: () => import('@/pages/lens/Reports.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/lens/chat',
    name: 'LensSmartChat',
    component: () => import('@/pages/lens/Chat.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/lens/assistants/:slug',
    redirect: (to) => `/lens/assistants/${to.params.slug}/chat`
  },
  {
    path: '/lens/assistants/:slug/chat',
    name: 'LensAssistantChat',
    component: () => import('@/pages/lens/Chat.vue'),
    props: (route) => ({
      assistantSlug: route.params.slug
    }),
    meta: { allowAnonymous: true }
  },
  {
    path: '/lens/assistants/:slug/qa',
    name: 'PublicQaList',
    component: () => import('@/pages/lens/PublicQaList.vue'),
    props: (route) => ({ slug: route.params.slug }),
    meta: { allowAnonymous: true }
  },
  {
    path: '/lens/qa/:token',
    name: 'PublicQa',
    component: () => import('@/pages/lens/PublicQa.vue'),
    props: (route) => ({ token: route.params.token }),
    meta: { allowAnonymous: true }
  },
  {
    path: '/lens/assistants/:slug/history',
    name: 'LensAssistantHistory',
    component: () => import('@/pages/lens/Chat.vue'),
    beforeEnter: (to) =>
      to.query.session
        ? {
            name: 'LensAssistantChat',
            params: { slug: to.params.slug },
            query: {
              session: to.query.session,
              ...(to.query.archived === 'true' ? { archived: 'true' } : {})
            },
            replace: true
          }
        : true,
    meta: { requiresAuth: true }
  },
  {
    path: '/lens/admin/:pathMatch(.*)*',
    redirect: (to) => {
      const pathMatch = to.params.pathMatch
      const suffix = Array.isArray(pathMatch)
        ? pathMatch.join('/')
        : pathMatch || 'assistants'
      return `/management/lens/${suffix}`
    }
  },
  {
    path: '/notifier',
    redirect: '/management/notifier/channels'
  },
  {
    path: '/notifier/stats',
    redirect: '/management/notifier/channels'
  },
  {
    path: '/notifier/records',
    redirect: '/management/notifier/records'
  },
  {
    path: '/notifier/channels',
    redirect: '/management/notifier/channels'
  },
  {
    path: '/notifier/settings',
    redirect: '/management/notifier/settings'
  },
  {
    path: '/notifier/config',
    redirect: '/management/notifier/settings'
  },
  {
    path: '/notifier/:pathMatch(.*)*',
    redirect: '/management/notifier/channels'
  },
  ...adminRoutes,
  {
    path: '/403',
    name: 'Forbidden',
    component: () => import('@/pages/NavigationError.vue'),
    props: { code: 403 }
  },
  {
    path: '/404',
    name: 'NotFound',
    component: () => import('@/pages/NavigationError.vue')
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'CatchAll',
    component: () => import('@/pages/NavigationError.vue')
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior(to) {
    if (to.meta.publicPagePreview && to.hash) return { el: to.hash }
    // Always scroll to top on route change for better UX
    return { top: 0 }
  }
})

// Navigation guards
router.beforeEach(async (to, from, next) => {
  const userStore = useUserStore()

  if (to.meta.requiresAuth) {
    const hasToken = !!localStorage.getItem('access_token')

    if (!hasToken) {
      next({ path: '/login', query: { next: to.fullPath } })
      return
    }

    // Home checks the session inside its loading and recovery screen.
    if (!userStore.user && to.name !== 'Home') {
      try {
        const authSuccess = await userStore.checkAuth()
        if (!authSuccess) {
          next({ path: '/login', query: { next: to.fullPath } })
          return
        }
      } catch {
        next({ path: '/login', query: { next: to.fullPath } })
        return
      }
    }

    const destination = getProtectedRouteRedirect(
      userStore.userInfo,
      to.meta,
      userStore.delegation
    )
    if (
      !destination &&
      to.meta.console === 'platform' &&
      userStore.delegation &&
      !(Date.parse(userStore.delegation.expires_at) > Date.now())
    ) {
      userStore.clearDelegation()
    }
    destination ? next(destination) : next()
  } else if (to.meta.requiresGuest && userStore.isAuthenticated) {
    next(getLandingPath(userStore.userInfo))
  } else {
    next()
  }
})

router.beforeResolve((to, from) =>
  prepareWorkspaceEntry(to, from, useUserStore())
)

export default router
