const assert = require('node:assert/strict');
const test = require('node:test');
const { buildRequestOptions, toOutputItems } = require('../dist/nodes/SistadimErp/request.js');

test('builds a relative request with query, JSON body, and bearer authentication', () => {
	const options = buildRequestOptions({
		credentials: {
			baseUrl: 'https://erp.example.com/api/',
			authType: 'bearer',
			bearerToken: 'secret-jwt',
		},
		method: 'POST',
		path: '/customers',
		query: { active: 'true' },
		headers: { 'X-Trace': 'test' },
		body: { name: 'Example' },
	});

	assert.equal(options.url, 'https://erp.example.com/api/customers');
	assert.equal(options.method, 'POST');
	assert.deepEqual(options.qs, { active: 'true' });
	assert.deepEqual(options.body, { name: 'Example' });
	assert.equal(options.headers.Authorization, 'Bearer secret-jwt');
	assert.equal(options.headers['X-Trace'], 'test');
});

test('uses X-Session-ID and allows no-auth calls', () => {
	const sessionRequest = buildRequestOptions({
		credentials: { baseUrl: 'http://erp.local', authType: 'session', sessionId: 'session-secret' },
		method: 'GET',
		path: 'health',
		query: {},
		headers: {},
	});
	assert.equal(sessionRequest.headers['X-Session-ID'], 'session-secret');
	assert.equal(sessionRequest.url, 'http://erp.local/health');

	const publicRequest = buildRequestOptions({
		credentials: { baseUrl: 'http://erp.local', authType: 'none' },
		method: 'GET',
		path: '/health',
		query: {},
		headers: {},
	});
	assert.deepEqual(publicRequest.headers, {});
});

test('rejects absolute and protocol-relative request paths', () => {
	const credentials = { baseUrl: 'https://erp.example.com', authType: 'none' };
	for (const path of ['https://other.example/path', '//other.example/path']) {
		assert.throws(
			() => buildRequestOptions({ credentials, method: 'GET', path, query: {}, headers: {} }),
			/relative API path/,
		);
	}
	assert.throws(
		() =>
			buildRequestOptions({
				credentials: { baseUrl: 'https://erp.example.com/api', authType: 'none' },
				method: 'GET',
				path: '../outside',
				query: {},
				headers: {},
			}),
		/configured HTTP\(S\) base URL/,
	);
});

test('converts response objects, arrays, and primitive responses into n8n items', () => {
	assert.deepEqual(toOutputItems({ ok: true }), [{ json: { ok: true } }]);
	assert.deepEqual(toOutputItems([{ id: 1 }, { id: 2 }]), [{ json: { id: 1 } }, { json: { id: 2 } }]);
	assert.deepEqual(toOutputItems('ok'), [{ json: { data: 'ok' } }]);
});
