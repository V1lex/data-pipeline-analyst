// A graph drag can lose its mouseup when the user switches applications.
export function installGraphDragRecovery(windowObject) {
  let dragging = false;
  const start = event => {
    if (event.button === 0 && event.target instanceof windowObject.Element && event.target.closest('.react-flow__pane')) dragging = true;
  };
  const end = () => { dragging = false; };
  const blur = () => {
    if (!dragging) return;
    dragging = false;
    windowObject.dispatchEvent(new windowObject.MouseEvent('mouseup', { bubbles: true, view: windowObject, button: 0 }));
  };
  windowObject.addEventListener('mousedown', start, true);
  windowObject.addEventListener('mouseup', end, true);
  windowObject.addEventListener('blur', blur);
  return () => {
    windowObject.removeEventListener('mousedown', start, true);
    windowObject.removeEventListener('mouseup', end, true);
    windowObject.removeEventListener('blur', blur);
  };
}
