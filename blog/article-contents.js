(() => {
  const menu = document.querySelector('.section-menu');
  const toggle = menu.querySelector('summary');
  document.addEventListener('click', event => {
    if (!menu.contains(event.target)) menu.open = false;
  });
  document.addEventListener('keydown', event => {
    if (menu.open && event.key === 'Escape') {
      menu.open = false;
      toggle.focus();
    }
  });
  menu.querySelector('nav').addEventListener('click', event => {
    const link = event.target.closest('a');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    menu.open = false;
    const section = document.getElementById(link.hash.slice(1));
    if (section) { section.tabIndex = -1; section.focus({preventScroll:true}); }
  });
})();
