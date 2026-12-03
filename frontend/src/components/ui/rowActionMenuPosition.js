export function rowActionMenuPosition(
  rect,
  { actions, iconAnchor, mobileSheet, placement, prototypeDesktop },
  { width, height, visualViewport }
) {
  const viewport =
    visualViewport &&
    (visualViewport.scale !== 1 ||
      visualViewport.offsetLeft !== 0 ||
      visualViewport.offsetTop !== 0 ||
      visualViewport.width < width - 1 ||
      visualViewport.height < height - 1)
      ? visualViewport
      : null

  const visibleWidth = viewport?.width ?? width
  const visibleHeight = viewport?.height ?? height
  const insetX = Math.min(8, visibleWidth / 4)
  const insetY = Math.min(8, visibleHeight / 4)
  const leftEdge = (viewport?.offsetLeft ?? 0) + insetX
  const topEdge = (viewport?.offsetTop ?? 0) + insetY
  const rightEdge = leftEdge + visibleWidth - 2 * insetX
  const bottomEdge = topEdge + visibleHeight - 2 * insetY
  const maxWidth = rightEdge - leftEdge
  const maxHeight = bottomEdge - topEdge

  if (mobileSheet && width <= 820) {
    if (!viewport) {
      return { left: '8px', right: '8px', bottom: '8px', width: 'auto' }
    }
    return {
      left: `${leftEdge}px`,
      bottom: `${height - bottomEdge}px`,
      width: `${maxWidth}px`,
      maxHeight: `${maxHeight}px`
    }
  }

  const menuWidth = Math.min(204, maxWidth)
  const gap = iconAnchor
    ? Math.max(0, 22 - rect.height / 2)
    : prototypeDesktop
      ? 8
      : 4
  const estimatedHeight = actions.reduce(
    (total, action) =>
      total +
      (action.divider ? 9 : 0) +
      (!action.divider || action.label ? rect.height : 0),
    10
  )
  const top = Math.max(rect.bottom + gap, topEdge)
  const bottom = Math.min(rect.top - gap, bottomEdge)
  const below = bottomEdge - top
  const above = bottom - topEdge
  const opensUpward = estimatedHeight > below && above > below
  const space = opensUpward ? above : below
  const overlapTrigger = space < rect.height + 10
  const endAnchor = iconAnchor
    ? rect.left + rect.width / 2 + 6
    : rect.right - (prototypeDesktop ? 8 : 0)
  const preferredLeft =
    placement === 'right' && rect.right + 4 + menuWidth <= rightEdge
      ? rect.right + 4
      : placement === 'right'
        ? rect.left - menuWidth - 4
        : endAnchor - menuWidth

  return {
    width: `${menuWidth}px`,
    left: `${Math.max(leftEdge, Math.min(preferredLeft, rightEdge - menuWidth))}px`,
    top: overlapTrigger ? `${topEdge}px` : opensUpward ? undefined : `${top}px`,
    bottom: !overlapTrigger && opensUpward ? `${height - bottom}px` : undefined,
    maxHeight: `${overlapTrigger ? maxHeight : space}px`
  }
}
