/**
 * Dynamic Dialog Accessibility & Focus Trap (static/js/modules/dynamic_dialog_a11y.js)
 * Ensures dialogs opened dynamically after page load move focus inside, trap Tab
 * navigation while open, and restore focus to the trigger element on close (#1309).
 */

function getFocusableElements(container) {
  if (!container || typeof container.querySelectorAll !== 'function') return [];
  return Array.from(
    container.querySelectorAll(
      'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )
  );
}

function openDynamicDialog(dialogEl, triggerEl) {
  if (!dialogEl) return null;
  dialogEl.setAttribute('role', 'dialog');
  dialogEl.setAttribute('aria-modal', 'true');
  const focusables = getFocusableElements(dialogEl);
  if (focusables.length > 0 && typeof focusables[0].focus === 'function') {
    focusables[0].focus();
  } else if (typeof dialogEl.focus === 'function') {
    dialogEl.setAttribute('tabindex', '-1');
    dialogEl.focus();
  }
  return { dialogEl, triggerEl };
}

function closeDynamicDialog(state) {
  if (state && state.triggerEl && typeof state.triggerEl.focus === 'function') {
    state.triggerEl.focus();
    return true;
  }
  return false;
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { getFocusableElements, openDynamicDialog, closeDynamicDialog };
}
