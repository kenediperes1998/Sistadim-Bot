import type {
	IExecuteFunctions,
	IHttpRequestMethods,
	INodeExecutionData,
	INodeType,
	INodeTypeDescription,
} from 'n8n-workflow';
import { buildRequestOptions, toOutputItems, type AuthType } from '../SistadimErp/request';

export class SistadimErp implements INodeType {
	description: INodeTypeDescription = {
		displayName: 'Sistadim ERP',
		name: 'sistadimErp',
		icon: 'file:sistadim.svg',
		group: ['transform'],
		version: 1,
		description: 'Call any endpoint in the Sistadim ERP API',
		defaults: {
			name: 'Sistadim ERP',
		},
		inputs: ['main'],
		outputs: ['main'],
		credentials: [
			{
				name: 'sistadimErpApi',
				required: true,
			},
		],
		properties: [
			{
				displayName: 'HTTP Method',
				name: 'method',
				type: 'options',
				options: [
					{ name: 'GET', value: 'GET' },
					{ name: 'POST', value: 'POST' },
					{ name: 'PUT', value: 'PUT' },
					{ name: 'PATCH', value: 'PATCH' },
					{ name: 'DELETE', value: 'DELETE' },
				],
				default: 'GET',
			},
			{
				displayName: 'Path',
				name: 'path',
				type: 'string',
				default: '/',
				placeholder: '/customers',
				required: true,
				description: 'API path relative to the Base URL in the credential.',
			},
			{
				displayName: 'Query Parameters',
				name: 'queryParameters',
				type: 'fixedCollection',
				typeOptions: { multipleValues: true },
				default: {},
				options: [
					{
						displayName: 'Parameter',
						name: 'parameter',
						values: [
							{ displayName: 'Name', name: 'name', type: 'string', default: '', required: true },
							{ displayName: 'Value', name: 'value', type: 'string', default: '' },
						],
					},
				],
			},
			{
				displayName: 'Send Body',
				name: 'sendBody',
				type: 'boolean',
				default: false,
			},
			{
				displayName: 'JSON Body',
				name: 'body',
				type: 'json',
				default: '{}',
				displayOptions: { show: { sendBody: [true] } },
			},
			{
				displayName: 'Additional Headers',
				name: 'additionalHeaders',
				type: 'fixedCollection',
				typeOptions: { multipleValues: true },
				default: {},
				options: [
					{
						displayName: 'Header',
						name: 'header',
						values: [
							{ displayName: 'Name', name: 'name', type: 'string', default: '', required: true },
							{ displayName: 'Value', name: 'value', type: 'string', default: '' },
						],
					},
				],
			},
		],
	};

	async execute(this: IExecuteFunctions): Promise<INodeExecutionData[][]> {
		const items = this.getInputData();
		const returnData: INodeExecutionData[] = [];

		for (let itemIndex = 0; itemIndex < items.length; itemIndex++) {
			const credentials = await this.getCredentials('sistadimErpApi');
			const authType = credentials.authType;
			if (authType !== 'none' && authType !== 'bearer' && authType !== 'session') {
				throw new Error('Unsupported Sistadim ERP authentication mode.');
			}

			const queryRows = this.getNodeParameter('queryParameters.parameter', itemIndex, []) as Array<{
				name: string;
				value: string;
			}>;
			const headerRows = this.getNodeParameter('additionalHeaders.header', itemIndex, []) as Array<{
				name: string;
				value: string;
			}>;
			const query: Record<string, string> = {};
			for (const { name, value } of queryRows) {
				if (name) query[name] = value;
			}
			const headers: Record<string, string> = {};
			for (const { name, value } of headerRows) {
				if (name) headers[name] = value;
			}

			const sendBody = this.getNodeParameter('sendBody', itemIndex) as boolean;
			const options = buildRequestOptions({
				credentials: {
					baseUrl: String(credentials.baseUrl ?? ''),
					authType: authType as AuthType,
					bearerToken: typeof credentials.bearerToken === 'string' ? credentials.bearerToken : undefined,
					sessionId: typeof credentials.sessionId === 'string' ? credentials.sessionId : undefined,
				},
				method: this.getNodeParameter('method', itemIndex) as IHttpRequestMethods,
				path: this.getNodeParameter('path', itemIndex) as string,
				query,
				headers,
				...(sendBody ? { body: this.getNodeParameter('body', itemIndex) } : {}),
			});

			const response = await this.helpers.httpRequest(options);
			for (const output of toOutputItems(response)) {
				returnData.push({ json: output.json, pairedItem: { item: itemIndex } });
			}
		}

		return [returnData];
	}
}
