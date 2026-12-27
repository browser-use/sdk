// Phone layout (under 1024px): product switch, closed groups, extra links and the dashboard button in the menu,
// a language picker on code groups and better line breaks in tables. Without this file the menu, the tabs and all content still work.
(() => {
  const PRODUCTS = [
    ['Cloud', '/cloud/quickstart', /^\/(?!open-source|cloud\/api-)/],
    ['Open source', '/open-source/introduction', /^\/open-source/],
    ['API', '/cloud/api-v4-overview', /^\/cloud\/api-/],
  ];
  const LINKS = [
    ['API v3', '/cloud/api-reference'],
    ['API v2', '/cloud/api-v2-overview'],
  ];

  const make = (tag, className, text = '') => {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = text;
    return element;
  };

  const link = (label, href, className = '') => {
    const a = make('a', className, label);
    a.href = href;
    if (a.origin !== location.origin) {
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
    }
    return a;
  };

  // Sections such as "Enterprise" become closed rows. Sections that only hold groups lose their label.
  const closeSections = (menu) => {
    menu.querySelectorAll('.sidebar-group-header').forEach((header, index) => {
      const list = header.nextElementSibling;
      if (!list) return;
      if (index === 0 || [...list.children].every((item) => item.querySelector(':scope > button'))) {
        header.classList.add('bu-menu-label');
        return;
      }
      const toggle = (open) => {
        list.hidden = !open;
        header.setAttribute('aria-expanded', open);
      };
      list.id ||= `bu-menu-${index}`;
      header.setAttribute('role', 'button');
      header.setAttribute('aria-controls', list.id);
      header.tabIndex = 0;
      header.addEventListener('click', () => toggle(list.hidden));
      header.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        toggle(list.hidden);
      });
      toggle(Boolean(list.querySelector('[aria-current="page"]')));
    });
  };

  const buildMenu = (menu) => {
    const items = menu.querySelector('#navigation-items');
    if (!items || menu.querySelector('.bu-menu-products')) return;
    const products = make('nav', 'bu-menu-products');
    products.setAttribute('aria-label', 'Products');
    for (const [label, href, match] of PRODUCTS) {
      const a = link(label, href);
      if (match.test(location.pathname)) a.setAttribute('aria-current', 'true');
      products.append(a);
    }
    const more = make('nav', 'bu-menu-more');
    more.setAttribute('aria-label', 'More');
    more.append(...LINKS.map(([label, href]) => link(label, href)));
    // The same links as the desktop top bar, from docs.json.
    document.querySelectorAll('#navbar .navbar-link a').forEach((a) => more.append(link(a.textContent.trim(), a.href)));
    items.parentElement.append(products);
    // The extra links go into the closed Help group. Products without one show them as rows.
    const help = [...menu.querySelectorAll('.sidebar-group-header')].find((header) => header.textContent.trim() === 'Help');
    if (help?.nextElementSibling) {
      for (const a of [...more.children]) {
        const item = make('li', '');
        item.append(a);
        help.nextElementSibling.append(item);
      }
    } else items.parentElement.append(more);
    const dashboard = document.querySelector('#topbar-cta-button a');
    if (dashboard) menu.append(link(`Open ${dashboard.textContent.trim().toLowerCase()}`, dashboard.href, 'bu-menu-cta'));
    closeSections(menu);
    menu.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest' });
  };

  // A native select that drives Mintlify's own tabs. CodeGroup's dropdown option lists languages, not our tab names.
  const buildPicker = (tablist) => {
    const bar = tablist.closest('[data-component-part="code-group-tab-bar"]');
    // Mintlify can replace the tab elements after a change, so look them up each time.
    const tabs = () => [...bar.querySelectorAll('[role="tab"]')];
    if (!bar || tabs().length < 2 || bar.querySelector('.bu-pick')) return;
    const picker = make('label', 'bu-pick');
    const select = make('select', '');
    select.setAttribute('aria-label', 'Tab');
    select.append(...tabs().map((tab, index) => new Option(tab.textContent.trim(), index)));
    const sync = () => {
      const index = tabs().findIndex((tab) => tab.getAttribute('aria-selected') === 'true');
      if (index >= 0 && select.selectedIndex !== index) select.selectedIndex = index;
    };
    select.addEventListener('change', () => tabs()[select.selectedIndex]?.click());
    new MutationObserver(sync).observe(bar, { childList: true, subtree: true, attributeFilter: ['aria-selected'] });
    sync();
    picker.append(select);
    bar.append(picker);
  };

  // Names in table cells wrap after signs such as "_" and "." or before a capital instead of in the middle of a word. Copied text is the same.
  const phone = matchMedia('(max-width: 1023px)');
  const wrapped = new WeakSet();
  const wrapNames = (code) => {
    if (wrapped.has(code)) return;
    wrapped.add(code);
    const walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT);
    const texts = [];
    while (walker.nextNode()) texts.push(walker.currentNode);
    for (const text of texts) {
      const parts = text.data.replace(/[_.(=,](?=[^\s./)\d-])|[\w}]\/(?=\w)|\w:(?=[a-z])|[a-z](?=[A-Z])/g, '$&\n').split('\n');
      // One very long word may still break anywhere, so it does not widen the table.
      if (parts.some((part) => /[^\s-]{21}/.test(part))) code.style.overflowWrap = 'anywhere';
      if (parts.length > 1) text.replaceWith(...parts.flatMap((part, index) => (index ? [document.createElement('wbr'), part] : [part])));
    }
  };

  // The window on the start page opens a small game (scripts/captcha-run.js). It is fetched when the page is ready and idle.
  // If that fails, the window stays a picture.
  let game;
  const addGame = (cursor) => {
    game ??= new Promise((ready) => (window.requestIdleCallback ?? setTimeout)(ready))
      .then(() => fetch('/game/captcha-run.json'))
      .then((response) => response.json())
      .then((code) => {
        const script = document.createElement('script');
        script.textContent = code;
        document.head.append(script);
      })
      .catch(() => {});
    game.then(() => {
      // The reader may have moved to another page while it loaded.
      if (cursor.isConnected) window.captchaRun?.attach(cursor, cursor.closest('.bu-window'));
    });
  };

  // A link to a heading inside a closed row opens the row. Mintlify then puts the row's own address in the URL,
  // so put the reader's address back before scrolling.
  let revealing = false;
  const reveal = (hash) => {
    let id = hash.slice(1);
    try {
      id = decodeURIComponent(id);
    } catch {
      return; // not a valid address
    }
    const target = !revealing && id && document.getElementById(id);
    let row = target && target.closest('details');
    if (!row) return;
    revealing = true;
    for (; row; row = row.parentElement.closest('details')) row.open = true;
    setTimeout(() => {
      if (location.hash !== hash) history.replaceState(history.state, '', hash);
      target.scrollIntoView();
      revealing = false;
    }, 100);
  };

  let queued = false;
  const update = () => {
    queued = false;
    const menu = document.getElementById('mobile-nav');
    if (menu) buildMenu(menu);
    document.querySelectorAll('.code-group [role="tablist"]').forEach(buildPicker);
    document.querySelectorAll('.bu-walker:not([data-captcha-run])').forEach(addGame);
    if (phone.matches) document.querySelectorAll('#content td code').forEach(wrapNames);
  };
  const start = () => {
    new MutationObserver(() => {
      if (!queued) requestAnimationFrame(update);
      queued = true;
    }).observe(document.body, { childList: true, subtree: true });
    update();
    reveal(location.hash);
  };

  phone.addEventListener('change', update);
  addEventListener('hashchange', (event) => reveal(new URL(event.newURL).hash));
  addEventListener('mintlify:navigate', () => reveal(location.hash));
  addEventListener('click', (event) => {
    const a = event.target.closest?.('a[href*="#"]');
    if (a && a.pathname === location.pathname) setTimeout(reveal, 0, a.hash);
  });
  if (document.readyState === 'complete') start();
  else addEventListener('load', start);
})();
