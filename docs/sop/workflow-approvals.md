# Set up and decide approvals under an ERPNext workflow

**Status:** designed, applies when P118 is released · **Owner of this SOP:** admin · **Last reviewed:** 1 December 2026

## Purpose

Payments, purchases, leave, expense claims, stock entries and other business documents are approved through
ERPNext workflows, on the Desk and in the phone app. The system enforces the owner's rule that **nobody approves
their own request** (owner, 1 December 2026), and that a document under a workflow is **submitted or cancelled only
through it**. To tell "sending for approval" apart from "deciding", it relies on two marks the admin sets on each
workflow. A workflow set up without them stops its own people from sending their requests; one with a wrong mark
would let them approve their own.

## Who

- **Admin (System Manager):** sets up and changes workflows, and ticks the two marks.
- **The person a document belongs to** (who made it, or an earlier amended version of it; the employee a leave
  application or expense claim is for; the employee a payment goes to): sends it for approval, withdraws it, cancels
  it, or takes it back to the first state. Never decides it.
- **Approvers** (the roles the workflow names): decide, on the Desk or in the phone app.

## When

- Every time a workflow is made or changed (a new state, a new transition, a new role).
- After a release that installs P118 for the first time: check the marks the migrate set (step 3).

## What the admin checks and does

1. **Each transition that only sends the document for approval** (for example Draft to Pending, done by the role
   that edits the draft): tick **Sends for approval** on the transition. Without it, the document's own person is
   refused ("You cannot approve your own document") when they send it.
2. **Each transition that only takes the request back** (for example Pending to Withdrawn, done by the person who
   asked): tick **Withdraws the request**. A move back into the first state and a move into a cancelled state
   (document status 2) need no mark; they are never decisions.
3. **Never tick either mark on a transition that decides** (approve, reject, check, pay): that would let a person
   approve their own request. After the first P118 migrate, read the transitions it ticked (the migrate's log lists
   them: those out of a Draft first state, allowed to the role that edits it, into another draft state) and untick
   any that decides.
4. **A workflow that starts in its waiting state** (for example Pending to Approved, no Draft): nothing to tick; its
   own person can never move it, which is right.
5. **Submit and cancel go through the workflow.** Give every submitting and cancelling step a transition into a state
   with that document status. A document under an active workflow cannot be submitted or cancelled beside it (the API,
   a bulk submit): it is refused (`not_through_workflow`).
6. **Frappe HR's "prevent self approval"** settings for leave and expense claims (HR Settings) stay ticked. The system
   ticks them at every migrate and refuses unticking them.
7. The app decides only the business apps' document types (ERPNext, Frappe HR, India Compliance, India Payroll, the
   payment apps). A workflow on one of our own modules' documents (attendance, face registrations, team assignments,
   tasks) is not decided in the app and does not change their own rules.

## What is recorded, and where

- The workflow and its marks are in ERPNext (Workflow, Workflow Transition); changes are in the document's version
  history. Each decision is in the document's timeline (the workflow's comment, with who acted).
- Refusals are not recorded as documents: the person sees the sentence. A pattern of refusals is a sign of a missing
  or wrong mark: check the workflow.

## When it goes wrong

- **"You cannot approve your own document" when sending:** the sending transition lacks **Sends for approval**. Tick
  it (step 1), after checking that it does not decide anything.
- **"Submit or cancel this document through its approval":** someone submitted or cancelled beside the workflow, or
  the workflow has no transition into a state with that document status. Use the workflow's action, or add the
  transition (step 5).
- **A person approved their own document:** a deciding transition has a mark. Untick it (step 3), tell the owner,
  and have another approver review the document. Record it as an incident.
- **Someone needs to approve their own request in an emergency:** not possible by design; another approver of the role
  decides. Delegation (P110) is the planned way to name a stand-in.
