window.API = {
  base: '',
  session: null,

  loadSession() {
    try {
      const saved = localStorage.getItem('sistadim_session');
      if (saved) this.session = JSON.parse(saved);
    } catch (error) {
      this.clearSession();
    }
    return this.session;
  },
  saveSession(session) {
    this.session = session;
    localStorage.setItem('sistadim_session', JSON.stringify(session));
  },
  clearSession() {
    this.session = null;
    localStorage.removeItem('sistadim_session');
  },
  headers() {
    const headers = { 'Content-Type': 'application/json' };
    if (this.session?.access_token) headers.Authorization = `Bearer ${this.session.access_token}`;
    if (this.session?.session_id) headers['X-Session-ID'] = this.session.session_id;
    return headers;
  },
  async call(method, path, body) {
    const response = await fetch(this.base + path, {
      method,
      headers: this.headers(),
      body: body ? JSON.stringify(body) : undefined,
      referrerPolicy: 'no-referrer',
    });
    if (response.status === 401) {
      this.clearSession();
      throw new Error('Session kedaluwarsa. Silakan login ulang.');
    }
    const contentType = response.headers.get('content-type') || '';
    if (!contentType.includes('application/json') && !contentType.includes('+json')) {
      if (!response.ok) {
        throw new Error('Layanan API SISTADIM tidak tersedia. Jalankan backend dan buka dashboard melalui server aplikasi.');
      }
      return {};
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = data.detail ?? data.message ?? data.error ?? `HTTP ${response.status}`;
      throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
    }
    return data;
  },

  login(username, password) {
    return this.call('POST', '/auth/login', { username, password }).then(response => {
      const session = response?.data || {};
      if (!session.access_token) throw new Error('Respons login tidak valid.');
      this.saveSession(session);
      return session;
    });
  },
  logout() {
    return this.call('POST', '/auth/logout').catch(() => {}).finally(() => this.clearSession());
  },

  me() { return this.call('GET', '/dashboard/me'); },
  overview() { return this.call('GET', '/dashboard/overview'); },
  invoiceList() { return this.call('GET', '/invoice/'); },
  invoiceDetail(sheet, batch, subAgent) {
    const query = subAgent ? `?sub_agent=${encodeURIComponent(subAgent)}` : '';
    return this.call('GET', `/invoice/${encodeURIComponent(sheet)}/${batch}${query}`);
  },
  invoiceColors() { return this.call('GET', '/invoice/colors'); },
  invoiceXlsxUrl(sheet, batch, { color, sub } = {}) {
    const params = new URLSearchParams();
    if (color) params.set('color', color);
    if (sub) params.set('sub_agent', sub);
    const query = params.toString();
    return `/invoice/xlsx/${encodeURIComponent(sheet)}/${batch}${query ? `?${query}` : ''}`;
  },
  paymentList() { return this.call('GET', '/payment/'); },
  paymentSummary({ sheet, start, end } = {}) {
    const params = new URLSearchParams();
    if (sheet) params.set('sheet_name', sheet);
    if (start) params.set('start_date', start);
    if (end) params.set('end_date', end);
    const query = params.toString();
    return this.call('GET', `/payment/summary${query ? `?${query}` : ''}`);
  },
  commissionList() { return this.call('GET', '/commission/'); },
  receivableOverview() { return this.call('GET', '/receivable/overview'); },
  penjualanList() { return this.call('GET', '/penjualan/'); },
  rejectList() { return this.call('GET', '/reject/'); },
  usersList() { return this.call('GET', '/users/'); },
  production(date, shift) {
    return this.call('GET', `/production/?date=${encodeURIComponent(date)}&shift=${encodeURIComponent(shift)}`);
  },
  delivery(date, shift) {
    return this.call('GET', `/delivery/?date=${encodeURIComponent(date)}&shift=${encodeURIComponent(shift)}`);
  },
  auditList(limit = 50) { return this.call('GET', `/audit/?limit=${limit}`); },
  nluMetrics() { return this.call('GET', '/nlu/metrics'); },
  nluHealth() { return this.call('GET', '/nlu/health'); },
  redisHealth() { return this.call('GET', '/redis'); },
  whatsappMetrics() { return this.call('GET', '/whatsapp/metrics'); },
  rootHealth() { return this.call('GET', '/'); },
  architecture() { return this.call('GET', '/architecture'); },
};
