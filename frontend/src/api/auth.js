import api from './index'

export const authApi = {
  // Login with email and password
  login(credentials) {
    return api.post('/v1/auth/login', credentials)
  },

  // Request an email verification code for passwordless login
  sendLoginCode(payload) {
    return api.post('/v1/auth/login/send-code', payload)
  },

  // Verify an email login code and receive JWT tokens
  verifyLoginCode(payload) {
    return api.post('/v1/auth/login/verify-code', payload)
  },

  async getRegistrationMode() {
    const { data } = await api.get('/v1/auth/registration-policy')
    return (data?.data ?? data)?.mode
  },

  // Get user profile
  getProfile() {
    return api.get('/v1/auth/user')
  },

  // Update user profile
  updateProfile(profileData) {
    return api.patch('/v1/auth/user', profileData)
  },

  sendAccountClosureCode() {
    return api.post('/v1/auth/user/close/send-code')
  },

  closeAccount(code) {
    return api.post('/v1/auth/user/close', { code })
  },

  // Logout
  logout() {
    return api.post('/v1/auth/logout')
  },

  // Refresh token
  refreshToken() {
    return api.post('/v1/auth/token/refresh')
  },

  // Mint a long-lived token for external agent clients (Codex / Claude)
  generateAgentToken(lifetimeMonths, description = '') {
    return api.post('/v1/auth/agent/token', {
      lifetime_months: lifetimeMonths,
      description
    })
  },

  listAgentTokens() {
    return api.get('/v1/auth/agent/tokens')
  },

  updateAgentTokenDescription(id, description) {
    return api.patch(`/v1/auth/agent/tokens/${id}`, { description })
  },

  revokeAgentToken(id) {
    return api.delete(`/v1/auth/agent/tokens/${id}`)
  },

  // Reset password - Send reset email
  resetPassword(email) {
    return api.post('/v1/auth/password/reset', { email })
  },

  validatePasswordResetLink(data) {
    return api.post('/v1/auth/password/reset/validate', data, { timeout: 5000 })
  },

  // Confirm password reset with uid and token
  confirmPasswordReset(data) {
    return api.post('/v1/auth/password/reset/confirm', data)
  },

  acceptTenantInvitation(data) {
    return api.post('/v1/auth/invitations/accept', data)
  },

  validateTenantInvitation(data) {
    return api.post('/v1/auth/invitations/validate', data, { timeout: 5000 })
  },

  // Change password (requires authentication)
  changePassword(passwordData) {
    return api.post('/v1/auth/password/change', passwordData)
  },

  // Complete OAuth setup (Google, WeChat, etc.)
  completeOAuthSetup(data) {
    return api.post('/v1/auth/oauth/complete-setup', data)
  },

  // Backward compatibility alias
  completeGoogleSetup(data) {
    return this.completeOAuthSetup(data)
  },

  // Check username availability
  checkUsernameAvailability(username) {
    return api.get(`/v1/auth/check-username/${username}`)
  },

  // Get available scenes
  getAvailableScenes(language) {
    return api.get('/v1/auth/scenes', {
      params: { language }
    })
  }
}

// Export individual functions for easier imports
export const {
  login,
  sendLoginCode,
  verifyLoginCode,
  getProfile,
  updateProfile,
  logout,
  refreshToken,
  generateAgentToken,
  listAgentTokens,
  updateAgentTokenDescription,
  revokeAgentToken,
  resetPassword,
  confirmPasswordReset,
  changePassword,
  completeOAuthSetup,
  completeGoogleSetup,
  checkUsernameAvailability,
  getAvailableScenes
} = authApi
