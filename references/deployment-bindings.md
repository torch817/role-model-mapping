# Optional deployment bindings

This file is optional. A role-model recommendation is complete without it. Read it only when the user has separately authorized applying a recommendation to a running system, and treat it as a description of the binding surface, not as permission.

Nothing here requires a logical alias, a routing layer, a specific deployment target, or any named platform. A role may bind directly to a provider model id. The chain below is a checklist of things that can exist, not a mandatory architecture.

## The binding chain

```
role  ->  logical identifier (optional)  ->  provider route or model id  ->  consumers  ->  capability metadata
```

- **Role** is the work described in the role card, not a model or a job title.
- **Logical identifier** is any stable name a runtime uses instead of a literal model id. When one exists, retargeting behind it changes one row and leaves call sites alone; literal pins multiply touch points. When none exists, binding the role straight to a provider route or model id is a complete answer.
- **Provider route or model id** is the concrete target: route identity including tier/region settings, or an exact model revision.
- **Consumers** are the deployment targets, processes, or profiles that resolve the binding. Inventory them before changing anything: a consumer that shares a route layer inherits the change, while a consumer with local overrides may not.
- **Capability metadata** is descriptive data attached to an identifier or target: context window, modality and tool hints, tokenizer limits. It often does not follow a retarget, so an identifier can point at a new target while its metadata still describes the old one. Treat metadata alignment as a separate, explicitly approved step.

## Saved versus live

Keep these apart in every report:

- **Saved** — what a configuration readback, control-plane query, or file now says. It proves the intended state was written and read back.
- **Live** — what observed traffic proves. A binding with no requests since the change has *unobserved* activation: not failed, not proven. Work already dispatched keeps the target it started with.

Never merge the two sentences. "Saved and read back; no traffic observed since" is honest. "Working in production" is not, without traffic.

## Pre-apply checklist

Use only after a written authorization that names the binding, the consumers, and who can roll back.

1. Record the authorization and its exact scope: which roles, identifiers, routes, and consumers.
2. Inventory every consumer and capture a before snapshot of the binding and of unrelated rows.
3. Check that each already-authorized credential or filter set can still reach the target; do not widen a filter to make it fit.
4. Change only through the supported mechanism. Do not edit a backing store directly.
5. Read back the saved state per consumer and compare non-target rows: only the intended bindings may differ.
6. State live activation explicitly, or state that it is unobserved. Do not run probes that were not authorized.
7. Align capability metadata in a separate step with its own approval; flag stale metadata as an open observation, not a routing defect.
8. Record rollback values and the exact reverse operation before finishing.
9. Report saved versus live, what changed, what did not, and what remains unobserved.

## What this document is not

- It grants no permission to change routing, configuration, metadata, or deployments.
- It does not make an alias, routing layer, deployment target, or control-plane call mandatory.
- It is not part of a pure recommendation; stop at the report unless applying was separately authorized.
