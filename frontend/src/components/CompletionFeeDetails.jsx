export default function CompletionFeeDetails({ fees, formatMoney, colors }) {
  return <>
    <div className="student-stat-grid" style={{ padding: '20px 22px', marginBottom: 0, gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))' }}>
      {[['Total Course Fee', fees.total_course_fee], ['Amount Paid', fees.amount_paid], ['Pending Balance', fees.pending_balance]].map(([label, value]) => <div key={label}>
        <div className="student-stat-label">{label}</div><strong style={{ fontSize: 18 }}>{formatMoney(value)}</strong>
      </div>)}
    </div>
    {(fees.records || []).map(record => <section key={record.fee_id} style={{ borderTop: `1px solid ${colors.border}`, padding: '16px 22px' }}>
      <h4 style={{ fontSize: 14, margin: '0 0 12px', overflowWrap: 'anywhere' }}>{record.course_name} · {record.batch_code}</h4>
      <dl style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '14px 18px', margin: '0 0 16px' }}>
        {[
          ['Course Fee', record.course_fee == null ? 'Not recorded' : formatMoney(record.course_fee)],
          ['Discount', record.discount_amount == null ? 'Not recorded' : formatMoney(record.discount_amount)],
          ['Fee After Discount', formatMoney(record.actual_fee)],
          ['Registration Fee', formatMoney(record.registration_amount)],
          ['Registration Date', record.registration_date || 'Not recorded'],
          ['Fee After Registration', formatMoney(record.payable_fee)],
          ['Payment Plan', record.payment_plan_label],
        ].map(([label, value]) => <div key={label}><dt style={{ fontSize: 11, color: colors.slate, marginBottom: 4 }}>{label}</dt><dd style={{ margin: 0, fontSize: 13, fontWeight: 600 }}>{value}</dd></div>)}
      </dl>
    </section>)}
    {fees.payment_history?.length > 0 && <div style={{ overflowX: 'auto', borderTop: `1px solid ${colors.border}` }}>
      <table className="student-table"><thead><tr><th>#</th><th>Payment Date</th><th>Method</th><th>Amount Paid</th><th>Balance</th><th>Notes</th></tr></thead>
        <tbody>{fees.payment_history.map((item, index) => <tr key={`${item.paid_at}-${index}`}>
          <td>{index + 1}</td><td>{item.paid_at || 'Not recorded'}</td><td>{item.payment_mode}</td><td>{formatMoney(item.amount)}</td>
          <td>{formatMoney(item.balance_after_payment)}</td><td>{item.notes || '—'}</td>
        </tr>)}</tbody>
      </table>
    </div>}
  </>
}
