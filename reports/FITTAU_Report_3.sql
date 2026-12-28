-- 3. Trainer activity. One row per completed class in the inner query.
SELECT T.TrainerID, T.FirstName, T.LastName,
       SUM(CASE WHEN B.SessionCategory = 'Regular' THEN 1 ELSE 0 END) AS RegularSessions,
       SUM(CASE WHEN B.SessionCategory = 'Regular' THEN B.Participants ELSE 0 END)
           AS RegularRegistrations,
       SUM(CASE WHEN B.SessionCategory = 'Special' THEN 1 ELSE 0 END) AS SpecialSessions,
       SUM(CASE WHEN B.SessionCategory = 'Special' THEN B.Participants ELSE 0 END)
           AS SpecialRegistrations,
       COUNT(*) AS TotalSessions
FROM Trainer T
JOIN (
    SELECT S.TrainerID, S.SlotID, S.SessionDate, F.SessionCategory,
           COUNT(R.MemberID) AS Participants
    FROM TrainingSession S
    JOIN FixedSlot F ON F.SlotID = S.SlotID
    LEFT JOIN Registers R
        ON R.SlotID = S.SlotID
       AND R.SessionDate = S.SessionDate
       AND R.CancellationDateTime IS NULL
    WHERE TIMESTAMPDIFF(HOUR, TIMESTAMP(S.SessionDate, F.StartTime), NOW()) >= 1
    GROUP BY S.TrainerID, S.SlotID, S.SessionDate, F.SessionCategory
) AS B ON T.TrainerID = B.TrainerID
GROUP BY T.TrainerID, T.FirstName, T.LastName
ORDER BY COUNT(*) DESC, T.TrainerID;
