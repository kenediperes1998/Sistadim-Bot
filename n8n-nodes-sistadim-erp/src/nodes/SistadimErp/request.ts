import type { GenericValue, IDataObject, IHttpRequestMethods } from 'n8n-workflow';

export type AuthType = 'none' | 'bearer' | 'session';

export interface RequestCredentials {
	baseUrl: string;
	authType: AuthType;
	bearerToken?: string;
	sessionId?: string;
}

export interface RequestInput {
	credentials: RequestCredentials;
	method: IHttpRequestMethods;
	path: string;
	query: Record<string, string>;
	headers: Record<string, string>;
	body?: GenericValue;
}

export interface RequestOptions {
	url: string;
	method: IHttpRequestMethods;
	headers: Record<string, string>;
	qs: Record<string, string>;
	body?: GenericValue;
	json: true;
}

export function buildRequestOptions(input: RequestInput): RequestOptions {
	const baseUrl = input.credentials.baseUrl.trim().replace(/\/+$/, '');
	if (!baseUrl) {
		throw new Error('Sistadim ERP Base URL is required.');
	}

	const path = input.path.trim();
	if (!path || /^[a-z][a-z\d+.-]*:/i.test(path) || path.startsWith('//')) {
		throw new Error('Path must be a non-empty relative API path.');
	}

	let base: URL;
	let requestUrl: URL;
	try {
		base = new URL(`${baseUrl}/`);
		requestUrl = new URL(path.replace(/^\/+/, ''), base);
	} catch {
		throw new Error('Sistadim ERP Base URL or request path is invalid.');
	}
	if (
		!['http:', 'https:'].includes(base.protocol) ||
		requestUrl.origin !== base.origin ||
		!requestUrl.pathname.startsWith(base.pathname)
	) {
		throw new Error('Sistadim ERP requests must use the configured HTTP(S) base URL.');
	}

	const headers = { ...input.headers };
	switch (input.credentials.authType) {
		case 'bearer': {
			const token = input.credentials.bearerToken?.trim();
			if (!token) throw new Error('Bearer JWT is required by the selected credential mode.');
			removeAuthHeaders(headers);
			headers.Authorization = `Bearer ${token}`;
			break;
		}
		case 'session': {
			const sessionId = input.credentials.sessionId?.trim();
			if (!sessionId) throw new Error('Session ID is required by the selected credential mode.');
			removeAuthHeaders(headers);
			headers['X-Session-ID'] = sessionId;
			break;
		}
		case 'none':
			break;
		default:
			throw new Error('Unsupported Sistadim ERP authentication mode.');
	}

	return {
		url: requestUrl.toString(),
		method: input.method,
		headers,
		qs: input.query,
		...(input.body === undefined ? {} : { body: input.body }),
		json: true,
	};
}

function removeAuthHeaders(headers: Record<string, string>): void {
	for (const name of Object.keys(headers)) {
		if (name.toLowerCase() === 'authorization' || name.toLowerCase() === 'x-session-id') {
			delete headers[name];
		}
	}
}

export function toOutputItems(response: unknown): Array<{ json: IDataObject }> {
	const values = Array.isArray(response) ? response : [response];
	return values.map((value) => ({
		json:
			value !== null && typeof value === 'object' && !Array.isArray(value)
				? (value as IDataObject)
				: { data: value as GenericValue },
	}));
}
