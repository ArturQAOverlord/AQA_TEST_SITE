// Витрина учебного магазина /shop (финальный проект). Данные — из /api/shop/..., токен входа — в localStorage.
// window.SHOP_BUG — баг витрины, который включает verify.py (мутант миссии capstone-*).
(() => {
  'use strict';

  const TOKEN_KEY = 'shop-token';
  const BUG = window.SHOP_BUG || null;
  const page = document.body.dataset.page;
  const $ = id => document.getElementById(id);

  const token = () => { try { return localStorage.getItem(TOKEN_KEY); } catch (e) { return null; } };
  const setToken = value => {
    try { value ? localStorage.setItem(TOKEN_KEY, value) : localStorage.removeItem(TOKEN_KEY); } catch (e) { /* приватный режим */ }
  };

  // 1490 -> «1 490 ₽» (обычный пробел — удобно сравнивать в тестах)
  const money = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ' ') + ' ₽';

  async function api(path, options = {}) {
    const headers = { ...(options.body ? { 'Content-Type': 'application/json' } : {}) };
    if (token()) headers.Authorization = 'Bearer ' + token();
    const resp = await fetch('/api/shop' + path, {
      method: options.method || 'GET', headers,
      body: options.body ? JSON.stringify(options.body) : undefined,
    });
    if (resp.status === 401 && options.auth !== false) {
      setToken(null);
      location.href = '/shop/login?next=' + encodeURIComponent(location.pathname);
      throw new Error('unauthorized');
    }
    const data = resp.status === 204 ? null : await resp.json().catch(() => null);
    return { ok: resp.ok, status: resp.status, data };
  }

  function requireLogin() {
    if (token()) return true;
    location.replace('/shop/login?next=' + encodeURIComponent(location.pathname));
    return false;
  }

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === 'text') node.textContent = v;
      else if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
      else if (v !== false && v != null) node.setAttribute(k, v === true ? '' : v);
    }
    node.append(...children);
    return node;
  }

  // ---------- шапка: пользователь и счётчик корзины ----------

  // Счётчик в шапке: ответ, пришедший позже более свежего изменения корзины, его не затирает
  let countVersion = 0;
  function setCount(n) { countVersion += 1; $('cart-count').textContent = n; }

  async function header() {
    const user = $('user-area');
    if (!token()) {
      user.replaceChildren(el('a', { href: '/shop/login', text: 'Войти' }));
      return;
    }
    const me = await api('/me', { auth: false });
    if (!me.ok) { setToken(null); return header(); }
    user.replaceChildren(
      el('span', { 'data-testid': 'username', text: me.data.username }),
      el('button', { type: 'button', class: 'link', text: 'Выйти', onclick: () => { setToken(null); location.href = '/shop'; } }));
    const version = countVersion;
    const cart = await api('/cart');
    if (version === countVersion) setCount(cart.data.count);
  }

  // ---------- вход ----------

  function login() {
    const form = $('login-form');
    form.addEventListener('submit', async e => {
      e.preventDefault();
      $('login-error').textContent = '';
      const r = await api('/auth', { method: 'POST', auth: false,
        body: { username: $('username').value.trim(), password: $('password').value } });
      if (!r.ok) { $('login-error').textContent = 'Неверный логин или пароль'; return; }
      setToken(r.data.access_token);
      const next = new URLSearchParams(location.search).get('next') || '';
      location.href = /^\/shop(\/[\w/-]*)?$/.test(next) ? next : '/shop';
    });
  }

  // ---------- каталог ----------

  function catalog() {
    const list = $('products'), empty = $('empty');
    const search = $('search'), category = $('category'), sort = $('sort');
    let timer = null, requestNo = 0;

    async function load() {
      const current = ++requestNo;
      const params = new URLSearchParams({ limit: 50 });
      if (search.value.trim()) params.set('q', search.value.trim());
      if (category.value) params.set('category', category.value);
      const r = await api('/products?' + params, { auth: false });
      if (current !== requestNo) return; // пока шёл запрос, фильтр уже поменяли
      let items = r.data.items;
      if (BUG === 'new-product-hidden') items = items.filter(p => p.id <= 23); // «закэшированный» каталог
      if (sort.value === 'price-asc' || (sort.value === 'price-desc' && BUG === 'sort-desc-broken')) {
        items = [...items].sort((a, b) => a.price - b.price);
      } else if (sort.value === 'price-desc') {
        items = [...items].sort((a, b) => b.price - a.price);
      }
      list.replaceChildren(...items.map(card));
      empty.hidden = items.length > 0;
      $('found').textContent = `Найдено товаров: ${items.length}`;
    }

    function card(p) {
      const titleId = `product-${p.id}-title`;
      const button = p.in_stock
        ? el('button', { type: 'button', class: 'primary', text: 'В корзину', onclick: () => add(p, button) })
        : el('button', { type: 'button', disabled: true, text: 'Нет в наличии' });
      return el('article', { class: 'product', 'data-testid': 'product-card', 'aria-labelledby': titleId },
        el('h3', { id: titleId, text: p.name }),
        el('p', { class: 'price', 'data-testid': 'product-price', text: money(p.price) }),
        button);
    }

    async function add(p, button) {
      if (!token()) { location.href = '/shop/login?next=/shop'; return; }
      button.disabled = true;
      const r = await api('/cart/items', { method: 'POST', body: { product_id: p.id, qty: 1 } });
      button.disabled = false;
      if (!r.ok) { toast(Object.values(r.data.errors || {})[0] || 'Не удалось добавить товар', true); return; }
      if (BUG !== 'badge-stale') setCount(r.data.count);
      toast(`«${p.name}» в корзине`);
    }

    search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, 250); });
    category.addEventListener('change', load);
    sort.addEventListener('change', load);
    load();
  }

  function toast(text, isError = false) {
    const box = $('toast');
    box.textContent = text;
    box.className = 'toast' + (isError ? ' error' : '');
    box.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { box.hidden = true; }, 2500);
  }

  // ---------- корзина ----------

  function renderSummary(cart) {
    $('cart-subtotal').textContent = money(cart.subtotal);
    $('cart-discount').textContent = cart.discount ? '−' + money(cart.discount) : money(0);
    $('cart-total').textContent = money(cart.total);
    $('promo-applied').textContent = cart.promo ? `Промокод ${cart.promo} применён: −${10}%` : '';
  }

  function cartPage() {
    if (!requireLogin()) return;
    const body = $('cart-lines');

    function render(cart) {
      setCount(cart.count);
      body.replaceChildren(...cart.items.map(line => {
        const update = qty => change(api(`/cart/items/${line.product_id}`, { method: 'PATCH', body: { qty } }));
        return el('tr', { 'data-testid': 'cart-line' },
          el('td', { 'data-testid': 'line-name', text: line.name }),
          el('td', { text: money(line.price) }),
          el('td', { class: 'qty' },
            el('button', { type: 'button', 'aria-label': 'Уменьшить количество', text: '−',
              disabled: line.qty <= 1, onclick: () => update(line.qty - 1) }),
            el('span', { 'data-testid': 'line-qty', text: line.qty }),
            el('button', { type: 'button', 'aria-label': 'Увеличить количество', text: '+',
              disabled: line.qty >= 10, onclick: () => update(line.qty + 1) })),
          el('td', { 'data-testid': 'line-sum', text: money(line.sum) }),
          el('td', {}, el('button', { type: 'button', class: 'link danger', text: 'Удалить',
            onclick: () => change(api(`/cart/items/${line.product_id}`, { method: 'DELETE' })) })));
      }));
      const empty = cart.items.length === 0;
      $('cart-empty').hidden = !empty;
      $('cart-table').hidden = empty;
      $('cart-side').hidden = empty;
      renderSummary(cart);
    }

    async function change(request) {
      const r = await request;
      if (r.ok) render(r.data);
    }

    $('promo-form').addEventListener('submit', async e => {
      e.preventDefault();
      const r = await api('/cart/promo', { method: 'POST', body: { code: $('promo').value } });
      $('promo-error').textContent = r.ok ? '' : r.data.errors.code;
      if (r.ok) { $('promo').value = ''; render(r.data); }
    });
    api('/cart').then(r => render(r.data));
  }

  // ---------- оформление ----------

  function checkout() {
    if (!requireLogin()) return;
    const form = $('checkout-form');
    let cart = null;

    const delivery = () => (form.querySelector('input[name="delivery"]:checked') || {}).value;

    function renderTotals() {
      if (!cart) return;
      renderSummary(cart);
      const method = delivery();
      const cost = method ? cart.delivery[method] : 0;
      $('delivery-cost').textContent = method ? (cost ? money(cost) : 'бесплатно') : '—';
      $('to-pay').textContent = money(cart.total + cost);
      $('address-field').hidden = method === 'pickup';
    }

    form.addEventListener('change', renderTotals);
    form.addEventListener('submit', async e => {
      e.preventDefault();
      for (const node of form.querySelectorAll('.field-error')) node.textContent = '';
      for (const node of form.querySelectorAll('[aria-invalid]')) node.removeAttribute('aria-invalid');
      const body = { name: $('name').value, email: $('email').value, phone: $('phone').value,
                     address: $('address').value, delivery: delivery() || null };
      const r = await api('/checkout', { method: 'POST', body });
      if (r.ok) { location.href = `/shop/orders/${r.data.id}`; return; }
      const errors = (r.data && r.data.errors) || { form: 'Не удалось оформить заказ' };
      for (const [field, message] of Object.entries(errors)) {
        const box = $(`${field}-error`) || $('form-error');
        box.textContent = message;
        const input = $(field);
        if (input) input.setAttribute('aria-invalid', 'true');
      }
    });

    api('/cart').then(r => {
      cart = r.data;
      setCount(cart.count);
      if (!cart.items.length) { location.replace('/shop/cart'); return; }
      $('checkout-items').replaceChildren(...cart.items.map(line =>
        el('li', { text: `${line.name} × ${line.qty} — ${money(line.sum)}` })));
      renderTotals();
    });
  }

  // ---------- заказы ----------

  const DELIVERY = { courier: 'Курьер', pickup: 'Самовывоз' };

  function orderPage() {
    if (!requireLogin()) return;
    api(`/purchases/${document.body.dataset.orderId}`).then(r => {
      if (!r.ok) { $('order').replaceChildren(el('p', { text: 'Заказ не найден' })); return; }
      const o = r.data;
      const number = BUG === 'wrong-order-number' ? 'A-' + (Number(o.number.slice(2)) - 1) : o.number;
      $('order-title').textContent = `Заказ ${number} оформлен`;
      $('order-items').replaceChildren(...o.items.map(line =>
        el('li', { text: `${line.name} × ${line.qty} — ${money(line.sum)}` })));
      $('order-delivery').textContent = `${DELIVERY[o.delivery]}: ${o.delivery_cost ? money(o.delivery_cost) : 'бесплатно'}`;
      $('order-discount').textContent = o.discount ? '−' + money(o.discount) : money(0);
      $('order-total').textContent = money(o.total);
      $('order').hidden = false;
    });
  }

  function ordersPage() {
    if (!requireLogin()) return;
    api('/purchases').then(r => {
      const orders = BUG === 'orders-page-empty' ? [] : r.data;
      $('orders-empty').hidden = orders.length > 0;
      $('orders-table').hidden = orders.length === 0;
      $('orders-lines').replaceChildren(...orders.slice().reverse().map(o => el('tr', {},
        el('td', {}, el('a', { href: `/shop/orders/${o.id}`, text: o.number })),
        el('td', { text: o.items.reduce((n, line) => n + line.qty, 0) }),
        el('td', { text: DELIVERY[o.delivery] }),
        el('td', { text: money(o.total) }))));
    });
  }

  const pages = { login, catalog, cart: cartPage, checkout, order: orderPage, orders: ordersPage };
  if (page !== 'login') header();
  (pages[page] || (() => {}))();
})();
