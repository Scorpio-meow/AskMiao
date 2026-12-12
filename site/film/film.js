(() => {
  const video = document.querySelector('[data-watch-video]');
  const chapters = Array.from(document.querySelectorAll('[data-chapter]'));
  const seekTo = (seconds) => {
    const apply = () => {
      if (seconds < video.duration) video.currentTime = seconds;
    };
    if (video.readyState >= HTMLMediaElement.HAVE_METADATA) apply();
    else video.addEventListener('loadedmetadata', apply, { once: true });
  };
  const requested = new URLSearchParams(window.location.search).get('t');
  if (requested !== null && /^\d+$/.test(requested)) seekTo(Number(requested));
  video.addEventListener('timeupdate', () => {
    const current = chapters.filter((chapter) => Number(chapter.dataset.chapter) <= video.currentTime).pop();
    chapters.forEach((chapter) => {
      if (chapter === current) chapter.setAttribute('aria-current', 'time');
      else chapter.removeAttribute('aria-current');
    });
  });
  chapters.forEach((chapter) => chapter.addEventListener('click', (event) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    window.history.replaceState(null, '', chapter.href);
    seekTo(Number(chapter.dataset.chapter));
    video.play().catch(() => video.focus());
  }));
})();