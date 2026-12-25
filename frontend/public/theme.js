// Runs before the first paint so the page never flashes the wrong theme.
(function () {
  try {
    var saved = localStorage.getItem('theme')
    var dark = saved ? saved === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches
    document.documentElement.classList.toggle('dark', dark)
  } catch (e) { /* storage is blocked: keep the light theme */ }
})()
