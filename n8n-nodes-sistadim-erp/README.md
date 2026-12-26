# n8n-nodes-sistadim-erp

Community node for sending generic HTTP requests to the Sistadim ERP API. It does not hard-code business operations, so it can call any endpoint enabled by the API.

## Install

In n8n, install `n8n-nodes-sistadim-erp` from **Settings → Community Nodes**. For a self-hosted installation, set `N8N_COMMUNITY_PACKAGES_ENABLED=true`, install the package in the n8n environment, then restart n8n.

For local development, run `npm install` and `npm run build` in this directory, then install the package directory in n8n.

## Configure credentials

Create a **Sistadim ERP API** credential:

- **Base URL**: API root, for example `https://erp.example.com`.
- **Authentication**: choose **Bearer JWT**, **X-Session-ID**, or **None (Public Endpoint)**.
- Enter the JWT or session ID in its password field. Values remain in n8n credentials and are not added to node output.

The ERP middleware authenticates private routes using `Authorization: Bearer <JWT>` or `X-Session-ID`. Public routes, including health endpoints, can be called with **None**; the API determines which routes are public.

## Use the node

Choose **Sistadim ERP**, select an HTTP method (`GET`, `POST`, `PUT`, `PATCH`, or `DELETE`), then enter the relative **Path** (for example `/customers`). Query parameters, a JSON body, and additional headers are optional. The response is returned as standard n8n items; a JSON array is split into one item per entry. HTTP/network errors are raised using n8n's normal error handling.

## Development

```sh
npm install
npm test
```
