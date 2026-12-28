-- 4. Future reservations already use the monthly allowance. Paid cancellations are retained.
SELECT R.MemberID, YEAR(R.SessionDate) AS SessionYear, MONTH(R.SessionDate) AS SessionMonth,
       SUM(CASE WHEN R.CancellationDateTime IS NULL THEN 1 ELSE 0 END)
           AS ActiveSpecialRegistrations,
       SUM(CASE WHEN R.CancellationDateTime IS NULL AND R.IsFreeSpecial = 1
                THEN 1 ELSE 0 END) AS FreeRegistrations,
       SUM(CASE WHEN R.IsFreeSpecial = 0 THEN 1 ELSE 0 END) AS PaidRegistrations,
       SUM(R.AmountPaid) AS TotalExtraPayments
FROM Registers R
JOIN SpecialSession S ON S.SlotID = R.SlotID AND S.SessionDate = R.SessionDate
GROUP BY R.MemberID, YEAR(R.SessionDate), MONTH(R.SessionDate)
ORDER BY YEAR(R.SessionDate) DESC, MONTH(R.SessionDate) DESC, R.MemberID;
