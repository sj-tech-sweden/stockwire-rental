// What deleting a device would affect: a device out on a job cannot be deleted
// (the job would keep counting it), and a case's contents are unpacked.
export function deviceDeleteImpact(device, devices = []) {
  const outOnJob = device?.current_job_id ? (device.current_job_code || String(device.current_job_id)) : null
  const packedCount = device?.id ? devices.filter(item => item.case_device_id === device.id).length : 0
  return { outOnJob, packedCount }
}

// Shows the delete confirmation for a device, or explains why it cannot be
// deleted. Resolves to true once the user confirms.
export function confirmDeviceDelete($q, t, device, devices) {
  const { outOnJob, packedCount } = deviceDeleteImpact(device, devices)
  if (outOnJob) {
    $q.notify({ type: 'warning', message: t('inventory.deviceOutOnJob', { code: outOnJob }) })
    return Promise.resolve(false)
  }
  const name = device?.asset_tag || device?.serial_number || ''
  let message = t('inventory.deleteDeviceConfirm', { name })
  if (packedCount) message += ` ${t('inventory.caseContentsUnpacked', { count: packedCount })}`
  return new Promise(resolve => {
    $q.dialog({
      title: t('inventory.deleteDevice'),
      message,
      cancel: t('app.actions.cancel'),
      ok: { label: t('app.actions.delete'), color: 'negative' },
      persistent: true,
    })
      .onOk(() => resolve(true))
      .onCancel(() => resolve(false))
      .onDismiss(() => resolve(false))
  })
}
