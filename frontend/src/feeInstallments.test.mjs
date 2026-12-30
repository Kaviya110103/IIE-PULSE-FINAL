import assert from 'node:assert/strict'
import { test } from 'node:test'
import { splitInstallments, editInstallment, savedInstallments } from './feeInstallments.js'

test('registration balance splits exactly across three installments', () => {
  assert.deepEqual(splitInstallments(3004600), [1001500, 1001500, 1001600])
})
test('editing first amount redistributes second and third', () => {
  assert.deepEqual(editInstallment(splitInstallments(3004600), 0, '12000'), [1200000, 902300, 902300])
})
test('editing second or third retains first and total', () => {
  assert.deepEqual(editInstallment([1200000, 902300, 902300], 1, '10000'), [1200000, 1000000, 804600])
  assert.deepEqual(editInstallment([1200000, 1000000, 804600], 2, '9000'), [1200000, 904600, 900000])
})
test('rejects negative, excessive and invalid values', () => {
  for (const value of ['-1', '30001', 'NaN', '', '12.345', '12.50']) assert.throws(() => editInstallment([1000000, 1000000, 1000000], 1, value))
})
test('balance changes discard stale customized amounts', () => {
  const plan = { installment_balance_cents: 30000, installment_amounts: [15000, 10000, 5000] }
  assert.deepEqual(savedInstallments(plan, 30000), [15000, 10000, 5000])
  assert.deepEqual(savedInstallments(plan, 60000), [20000, 20000, 20000])
})

test('uneven remainder stays whole rupees after editing', () => {
  assert.deepEqual(editInstallment(splitInstallments(3004700), 0, '12000'), [1200000, 902300, 902400])
})
