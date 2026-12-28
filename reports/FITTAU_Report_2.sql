-- 2. Age at the session date. Keep all five groups, including empty ones.
SELECT G.AgeGroup,
       COUNT(DISTINCT B.MemberID) AS TotalMembers,
       COUNT(B.MemberID) AS TotalRegistrations,
       SUM(CASE WHEN B.SessionCategory = 'Special' THEN 1 ELSE 0 END) AS SpecialRegistrations,
       SUM(CASE WHEN B.StartTime < '12:00:00' THEN 1 ELSE 0 END) AS MorningSessions,
       SUM(CASE WHEN B.StartTime >= '12:00:00' AND B.StartTime < '17:00:00'
                THEN 1 ELSE 0 END) AS AfternoonSessions,
       SUM(CASE WHEN B.StartTime >= '17:00:00' THEN 1 ELSE 0 END) AS EveningSessions,
       SUM(CASE WHEN B.AmountPaid IS NULL THEN 0 ELSE B.AmountPaid END) AS TotalExtraPayments
FROM (
    SELECT 0 AS MinAge, 25 AS MaxAge, 'Up to 25' AS AgeGroup
    UNION ALL SELECT 26, 35, '26-35'
    UNION ALL SELECT 36, 45, '36-45'
    UNION ALL SELECT 46, 55, '46-55'
    UNION ALL SELECT 56, 9999, '56+'
) AS G
LEFT JOIN (
    SELECT R.MemberID, R.AmountPaid, F.StartTime, F.SessionCategory,
           TIMESTAMPDIFF(YEAR, U.BirthDate, S.SessionDate) AS AgeYears
    FROM Registers R
    JOIN `User` U ON U.UserID = R.MemberID
    JOIN TrainingSession S ON S.SlotID = R.SlotID AND S.SessionDate = R.SessionDate
    JOIN FixedSlot F ON F.SlotID = S.SlotID
    WHERE R.CancellationDateTime IS NULL
      AND TIMESTAMPDIFF(HOUR, TIMESTAMP(S.SessionDate, F.StartTime), NOW()) >= 1
) AS B ON B.AgeYears BETWEEN G.MinAge AND G.MaxAge
GROUP BY G.MinAge, G.AgeGroup
ORDER BY G.MinAge;
