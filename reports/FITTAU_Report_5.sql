-- 5. Only completed sessions. A paid cancellation still contributes to revenue.
SELECT S.SessionDate,
       COUNT(DISTINCT S.SlotID) AS TotalSessions,
       COUNT(R.MemberID) - COUNT(R.CancellationDateTime) AS ActiveRegistrations,
       COUNT(R.CancellationDateTime) AS CancelledRegistrations,
       SUM(CASE WHEN R.AmountPaid IS NULL THEN 0 ELSE R.AmountPaid END) AS TotalExtraPayments
FROM TrainingSession S
JOIN FixedSlot F ON F.SlotID = S.SlotID
LEFT JOIN Registers R ON R.SlotID = S.SlotID AND R.SessionDate = S.SessionDate
WHERE TIMESTAMPDIFF(HOUR, TIMESTAMP(S.SessionDate, F.StartTime), NOW()) >= 1
GROUP BY S.SessionDate
ORDER BY S.SessionDate DESC;
