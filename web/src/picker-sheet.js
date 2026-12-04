const narrow = matchMedia("(max-width: 600px)");
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

function springFrames(from, to, velocity, duration) {
  const frames = Array.from({ length: 21 }, (_, index) => {
    const offset = index / 20;
    const seconds = offset * duration / 1000;
    const distance = from - to;
    const damping = 23;
    // Critically damped response. Its initial slope matches the release velocity.
    const position = to + (distance + (velocity + damping * distance) * seconds) * Math.exp(-damping * seconds);
    return { offset, transform: `translateY(${index === 20 ? to : position}px)` };
  });
  return frames;
}

export function pickerSheet(dialog) {
  const grip = dialog.querySelector(".picker-grip");
  let transition;
  let drag;

  function settle(from, to, velocity, close = false) {
    transition?.cancel();
    dialog.style.removeProperty("transform");
    if (reducedMotion.matches) {
      if (close) dialog.close();
      return;
    }
    const duration = 300;
    const animation = dialog.animate(springFrames(from, to, velocity, duration), {
      duration, fill: "both",
    });
    transition = animation;
    animation.onfinish = () => {
      if (transition !== animation) return;
      transition = null;
      animation.cancel();
      if (close && dialog.open) dialog.close();
    };
  }

  grip.addEventListener("pointerdown", (event) => {
    if (!narrow.matches || !event.isPrimary || event.button !== 0) return;
    const transform = getComputedStyle(dialog).transform;
    const position = transform === "none" ? 0 : new DOMMatrixReadOnly(transform).m42;
    transition?.cancel();
    transition = null;
    drag = { id: event.pointerId, origin: event.clientY - position, y: event.clientY,
      at: event.timeStamp, position, velocity: 0 };
    dialog.style.transform = `translateY(${position}px)`;
    grip.setPointerCapture(event.pointerId);
  });
  grip.addEventListener("pointermove", (event) => {
    if (drag?.id !== event.pointerId) return;
    const elapsed = (event.timeStamp - drag.at) / 1000;
    if (elapsed > 0) drag.velocity = Math.max(-2400, Math.min(2400, (event.clientY - drag.y) / elapsed));
    drag.y = event.clientY;
    drag.at = event.timeStamp;
    const offset = event.clientY - drag.origin;
    drag.position = offset >= 0 ? offset : Math.max(-18, offset * 0.2);
    dialog.style.transform = `translateY(${drag.position}px)`;
  });
  function stop(event) {
    if (drag?.id !== event.pointerId) return;
    const { position, at, velocity } = drag;
    drag = null;
    const release = event.type === "pointerup" && event.timeStamp - at < 85 ? velocity : 0;
    const dismiss = event.type === "pointerup" && position > 24 &&
      position + Math.max(0, release) * 0.11 > Math.min(116, dialog.offsetHeight * 0.24);
    settle(position, dismiss ? dialog.offsetHeight + 8 : 0, release, dismiss);
  }
  grip.addEventListener("pointerup", stop);
  grip.addEventListener("pointercancel", stop);
  grip.addEventListener("lostpointercapture", stop);
  dialog.addEventListener("close", () => {
    drag = null;
    transition?.cancel();
    transition = null;
    dialog.style.removeProperty("transform");
  });

  return () => {
    dialog.showModal();
    if (narrow.matches) settle(24, 0, 0);
  };
}
