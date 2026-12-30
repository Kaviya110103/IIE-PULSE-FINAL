export function splitInstallments(total) {
  const roundedTotal = Math.round(total / 100) * 100
  const first = Math.floor(roundedTotal / 300) * 100
  return [first, first, roundedTotal - first * 2]
}

export function savedInstallments(plan, total) {
  return plan.installment_balance_cents === total && plan.installment_amounts?.length === 3 && plan.installment_amounts.every(amount => amount % 100 === 0)
    ? plan.installment_amounts : splitInstallments(total)
}

export function editInstallment(amounts, index, value) {
  if (!/^\d+$/.test(String(value))) throw new Error('Enter a whole rupee installment amount')
  const cents = Math.round(Number(value) * 100)
  const total = amounts.reduce((sum, amount) => sum + amount, 0)
  const available = index === 0 ? total : total - amounts[0]
  if (!Number.isSafeInteger(cents) || cents > available) throw new Error('Amount exceeds the available schedule balance')
  if (index === 0) {
    const second = Math.floor((total - cents) / 200) * 100
    return [cents, second, total - cents - second]
  }
  return index === 1 ? [amounts[0], cents, available - cents] : [amounts[0], available - cents, cents]
}
