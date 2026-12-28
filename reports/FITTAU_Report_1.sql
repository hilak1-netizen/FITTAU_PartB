-- 1. Occupancy by fixed slot. Count active bookings for each completed class first.
SELECT A.SlotID, A.DayOfWeek, A.StartTime, A.SessionCategory,
       COUNT(B.SessionDate) AS TotalSessions,
       AVG(B.Participants) AS AverageParticipants
FROM FixedSlot A
LEFT JOIN (
    SELECT S.SlotID, S.SessionDate, COUNT(R.MemberID) AS Participants
    FROM TrainingSession S
    JOIN FixedSlot F ON F.SlotID = S.SlotID
    LEFT JOIN Registers R
        ON R.SlotID = S.SlotID
       AND R.SessionDate = S.SessionDate
       AND R.CancellationDateTime IS NULL
    WHERE TIMESTAMPDIFF(HOUR, TIMESTAMP(S.SessionDate, F.StartTime), NOW()) >= 1
    GROUP BY S.SlotID, S.SessionDate
) AS B ON A.SlotID = B.SlotID
GROUP BY A.SlotID, A.DayOfWeek, A.StartTime, A.SessionCategory
ORDER BY AVG(B.Participants) DESC, A.SlotID;
