export function getTenantSetupProgress(setup = {}) {
  const steps = [
    ['model', setup.model_configured],
    ...(setup.knowledge_required
      ? [['datasource', setup.datasource_configured]]
      : []),
    ['assistant', setup.assistant_configured]
  ]
  return {
    steps: steps.map(([key]) => key),
    total: steps.length,
    completed: steps.filter(([, done]) => done).length
  }
}
