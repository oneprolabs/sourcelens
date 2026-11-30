const PROVIDER_LABELS = {
  agione: 'AGIOne',
  openai: 'OpenAI',
  openai_compatible: 'OpenAI Compatible',
  azure_openai: 'Azure OpenAI',
  gemini: 'Google Gemini',
  anthropic: 'Anthropic',
  mistral: 'Mistral',
  dashscope: 'Dashscope (Qwen)',
  deepseek: 'DeepSeek',
  xai: 'xAI (Grok)',
  minimax: 'MiniMax',
  moonshot: 'Moonshot (Kimi)',
  zai: 'Z.AI (GLM)',
  volcengine: 'Volcengine (Doubao)',
  meta_llama: 'Meta Llama',
  amazon_nova: 'Amazon Nova',
  nvidia_nim: 'NVIDIA NIM',
  openrouter: 'OpenRouter'
}

export function providerLabel(provider) {
  return (
    (Object.hasOwn(PROVIDER_LABELS, provider) && PROVIDER_LABELS[provider]) ||
    provider ||
    '–'
  )
}
