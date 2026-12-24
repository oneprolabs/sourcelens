import { Blocks, BrainCircuit, Cpu, SquareTerminal } from '@lucide/vue'

export const RUNTIME_PLUGIN_ICONS = {
  blocks: Blocks,
  'brain-circuit': BrainCircuit,
  cpu: Cpu,
  'terminal-square': SquareTerminal
}

export function runtimePluginIconName(name) {
  return typeof name === 'string' && Object.hasOwn(RUNTIME_PLUGIN_ICONS, name)
    ? name
    : 'blocks'
}

export function resolveRuntimePluginIcon(name) {
  return RUNTIME_PLUGIN_ICONS[runtimePluginIconName(name)]
}
