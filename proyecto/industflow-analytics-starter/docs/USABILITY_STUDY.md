# TFM Usability Study

This study records real participant feedback. Do not create synthetic responses.

## Guided session

Each participant receives approximately 15 minutes to:

1. Identify the highest-priority incident.
2. Explain why its signals were grouped.
3. Open the original evidence.
4. Ask the assistant a contextual question.
5. Start an investigation.
6. Review an operational action plan.
7. Explain one displayed limitation.

Record the participant using a pseudonymous identifier, completed tasks out of
seven, duration, doubts and whether they incorrectly interpreted correlation as
demonstrated causality.

## Ratings

Submit ratings from 1 to 5 for answer comprehension, problem identification,
incident clarity, evidence trust, navigation ease and perceived usefulness.

```json
{
  "participantId": "participant_01",
  "tasksCompleted": 7,
  "durationMinutes": 12,
  "answerComprehension": 5,
  "problemIdentification": 4,
  "incidentClarity": 4,
  "evidenceTrust": 5,
  "navigationEase": 4,
  "perceivedUsefulness": 5,
  "interpretedCorrelationAsCausality": false,
  "errorsOrDoubts": "",
  "comment": ""
}
```

Submit the response to:

`POST /api/evaluations/{evaluation_id}/usability-feedback`

Acceptance requires at least three real participants, task completion of at
least 85%, average rating of at least 4/5 and zero causality misinterpretations.
