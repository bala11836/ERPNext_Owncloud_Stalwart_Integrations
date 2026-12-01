# Dual approval for super-administrator access (A13)

**Status:** draft; the model is not decided (P28) · **Owner of this SOP:** owner · **Last reviewed:** 1 December 2026

## Purpose

Super-administrator access to the business system can change anything. P28 plans that two independent people
approve it, with their own passkeys. Two open sessions or two authenticators on one identity are not two people.

## Who

- **Owner:** decides the model, and who may request and approve.
- **Two approvers:** named by the owner.

## When

Before a privileged session or a sensitive change, once the model is built.

## Steps (today)

Until P28 is built there is no second approval in the system. Today:
1. Super-administrator work is done only by the people the owner names, and only for the task at hand.
2. The owner is told before it starts, and the work is recorded afterwards.
3. Direct `Administrator` sign-in, API tokens and impersonation ([A6](admin-impersonation.md)) follow the same rule.

## Checks

- Every privileged session has a named person, a reason and a record.

## Record

Who, when, why and what changed, in the private operations repository.

## When it goes wrong

- **A privileged session nobody announced:** tell the owner at once; treat it as an incident.

## Private companion

The named people are in the private operations repository.

Open: the approval model (once for a short privileged session, both people staying signed in, or approval per
action), who may request and approve, how long a session lasts, and emergency access (P28; the owner deferred the
choice until it is built).

Open: an ERP-only gate does not control the deployment tool, SSH or database administrators; how those are
governed is part of the same decision (P28).
