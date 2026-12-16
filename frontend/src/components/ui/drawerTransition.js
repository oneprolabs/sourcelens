const TRANSITION_FALLBACK_DELAY = 100

export function runDrawerTransition(element, direction, duration, done, side) {
  if (element.ownerDocument?.hidden) {
    done()
    return
  }

  const panel = element.querySelector('[data-drawer-panel]')
  if (typeof element.animate !== 'function' || !panel) {
    done()
    return
  }

  const easing =
    direction === 'enter'
      ? 'cubic-bezier(0, 0, 0.2, 1)'
      : 'cubic-bezier(0.4, 0, 1, 1)'
  const options = { duration, easing, fill: 'both' }
  const backdropFrames = [{ opacity: 0 }, { opacity: 1 }]
  const panelFrames = [
    { transform: side === 'left' ? 'translateX(-100%)' : 'translateX(100%)' },
    { transform: 'translateX(0)' }
  ]
  if (direction === 'leave') {
    backdropFrames.reverse()
    panelFrames.reverse()
  }
  const animations = [
    element.animate(backdropFrames, options),
    panel.animate(panelFrames, options)
  ]
  let completed = false

  const complete = () => {
    if (completed) return
    completed = true
    clearTimeout(fallbackTimer)
    animations.forEach((animation) => animation.cancel())
    done()
  }
  const fallbackTimer = setTimeout(
    complete,
    duration + TRANSITION_FALLBACK_DELAY
  )

  Promise.allSettled(animations.map((animation) => animation.finished)).then(
    complete
  )
}
