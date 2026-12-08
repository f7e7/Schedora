# Publication, amendments and notifications

The Persian RTL workspace at `/scheduling/publication` shows readiness and blockers, the active publication and earlier versions, amendments, in-app notifications and delivery counts. Publish requires a current, explicit university-wide publisher grant. The President grant authorizes review decisions. The existing member administration workflow grants either role explicitly.

## Activation

The activation command pins the submission, schedule revision and expected active publication (null for the first publication). The server uses the same university transaction lock as governance and academic writes. It checks the latest affirmative decision for that semester, the exact approved revision, the latest department selections and the current snapshot digest. Independent validation runs again on the frozen placements. Completeness, hard validity and approved negotiable limits are separate checks. Match Score has no role in the decision.

The institutional `publication` policy must be approved and effective on the database UTC command date. University-wide and semester-scoped revisions can be used, with existing explicit priority and conflict detection. A semester scope identifies the affected semester and can take effect before teaching starts. The typed payload explicitly declares `allow_publication`, `allow_amendments`, `allow_negotiable_conflicts`, `notify_affected_students` and `notify_affected_instructors`. All values require institutional approval. Missing, invalid and conflicting policies block activation. The publication record pins the resolved policy and its activation ID separately from the solver snapshot.

PostgreSQL stores an append-only publication chain. A tenant-and-semester unique constraint permits one root (including null predecessors) and one successor per predecessor. An insert checks that the predecessor already exists. The only record without a successor is active. Each row pins an affirmative decision and its exact submitted revision, activation actor, timestamp and fresh validator evidence. A successful activation and all notification intents commit together. Historical records and their placements remain inspectable by university-scoped authorized users.

## Amendments

Assemble a new independently verified composite through the existing governance workflow. Before submitting it to the President, a scheduling operator registers an amendment against the currently active publication, new composite and exact revision, with a reason. The server derives added, removed and changed future occurrences from frozen versions. It compares times, room, calendar identity and academic component facts, including instructor, audience and resource allocation. A change to a past or in-progress session on either side blocks the amendment. A component-wide change that would alter an elapsed occurrence must be represented by inputs that preserve that occurrence before it can proceed.

The President reviews the exact proposal together with the linked amendment. Activation recalculates the amendment against the current database clock to catch sessions that started during review. A competing activation, changed input, or stale selection requires refreshing the relevant revision and approval. The previous publication continues to be readable.

## Delivery

The in-app channel works without mail configuration. The outbox resolves eligible recipients from the affected frozen components and active matching student or professor membership and grants. An amendment covers the old and new audience where applicable. Deduplication is per publication, membership and channel. The existing worker claims due rows using PostgreSQL row locks and `SKIP LOCKED`. Delivery makes the existing row visible in the inbox in the same transaction. A rolled-back attempt cannot leave a visible duplicate. Transient storage failures use exponential backoff and become visible as terminal failures after five attempts. A revoked or disabled recipient is excluded; inbox reads also recheck current entitlement. The notification text contains no personal timetable details. Publishers see only counts by status. Outbound publication email and external provider delivery are outside this channel.

## API

Paths are relative to the university-and-semester scheduling prefix `/publications`.

| Path | Operation |
| --- | --- |
| `GET /`, `GET /{id}` | Read phase history or one immutable publication and its placements. |
| `GET /approved` | Read the latest affirmative decision's submission and revision IDs as a publisher. |
| `POST /readiness` | Run the same preconditions as activation without writing a publication. |
| `POST /` | Activate the exact approved revision with the expected current head. |
| `POST /amendments` | Register the computed future difference against the current head before governance review. |
| `GET /notification-status` | Publisher-only delivery counts for the semester. |
| `GET /notifications` | Read the authenticated recipient's generic in-app notices. |
