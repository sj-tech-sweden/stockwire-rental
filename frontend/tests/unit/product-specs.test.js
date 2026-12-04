import { describe, expect, it } from 'vitest'
import {
  calculateCameraSensorWidth,
  calculateSpeakerThrow,
  addConnectorGroup,
  addFixtureChannelMode,
  getCameraSensorWidth,
  getConnectorGroups,
  getFixtureChannelModes,
  getSpeakerThrowValue,
  PRODUCT_SPEC_GROUPS,
  PRODUCT_SPEC_FIELDS,
  productSpecDisplayGroups,
  removeConnectorGroup,
  removeFixtureChannelMode,
  removeSpecGroup,
  populatedSpecGroups,
  setSpeakerThrowManualMode,
  updateConnectorGroup,
  updateFixtureChannelMode,
  withCalculatedCameraSensorWidth,
  STAGEWIRE_CONNECTOR_OPTIONS,
  STAGEWIRE_STAGEBOX_PROTOCOLS,
  getStageboxSpec,
  addStageboxSpec,
  removeStageboxSpec,
  getStageboxDigitalPorts,
  addStageboxDigitalPort,
  updateStageboxDigitalPort,
  removeStageboxDigitalPort,
  describeStageboxSpec,
  DIGITAL_PORT_ROLES,
  DEVICE_CLASSES,
  addMixerSpec,
  addMixerExpansionPort,
  updateMixerExpansionPort,
  getMixerExpansionPorts,
} from '../../src/utils/productSpecs.js'

describe('speaker product specifications', () => {
  it('exposes dispersion and calculated throw in the speaker group', () => {
    const speakerFields = PRODUCT_SPEC_GROUPS.find((group) => group.key === 'speaker').fields

    expect(speakerFields).toContain('dispersion_h_deg')
    expect(speakerFields).toContain('throw_m')
    expect(speakerFields).toContain('target_spl_db')
    expect(PRODUCT_SPEC_FIELDS.dispersion_h_deg.unit).toBe('°')
    expect(PRODUCT_SPEC_FIELDS.throw_m.unit).toBe('m')
  })

  it('exposes the acoustic fields Stagewire needs for its speaker level estimate', () => {
    const speakerFields = PRODUCT_SPEC_GROUPS.find((group) => group.key === 'speaker').fields

    // vertical dispersion and sensitivity are new; the power it is driven with is spk_power_w
    expect(speakerFields).toEqual(expect.arrayContaining([
      'dispersion_v_deg', 'spk_sensitivity_db', 'spk_power_w', 'dispersion_h_deg',
    ]))
    expect(PRODUCT_SPEC_FIELDS.dispersion_v_deg).toMatchObject({ type: 'number', max: 360, unit: '°' })
    expect(PRODUCT_SPEC_FIELDS.spk_sensitivity_db).toMatchObject({ type: 'number', min: 0, unit: 'dB' })
  })

  it('shows and removes the new fields with the speaker group', () => {
    const specs = { dispersion_v_deg: 40, spk_sensitivity_db: 99.5 }
    expect(populatedSpecGroups(specs).map((group) => group.key)).toEqual(['speaker'])
    expect(removeSpecGroup({ ...specs, spk_power_w: 800 }, 'speaker')).toEqual({})
  })

  describe('Stagewire connector specifications', () => {
    it('creates, normalizes, and removes connector groups', () => {
      let specs = addConnectorGroup({ power_inlet: 'iec_c13' })
      specs = updateConnectorGroup(specs, 0, 'connector', 'DANTE')
      specs = updateConnectorGroup(specs, 0, 'direction', 'out')
      specs = updateConnectorGroup(specs, 0, 'count', '4')
      specs = updateConnectorGroup(specs, 0, 'signal', 'audio')

      expect(specs).toEqual({
        power_inlet: 'iec_c13',
        connectors: [{ connector: 'dante', direction: 'out', count: 4, signal: 'audio' }],
      })
      expect(removeConnectorGroup(specs, 0)).toEqual({ power_inlet: 'iec_c13' })
    })

    it('reads legacy connector names as bidirectional single connectors', () => {
      expect(getConnectorGroups({
        connectors: ['sdi', 'Custom Connector', { connector: 'HDMI', direction: 'unknown', count: 0 }],
      })).toEqual([
        { connector: 'sdi', direction: 'both', count: 1 },
        { connector: 'custom connector', direction: 'both', count: 1 },
        { connector: 'hdmi', direction: 'both', count: 1 },
      ])
    })

    it('includes connector specs in product information display groups', () => {
      const groups = productSpecDisplayGroups({
        connectors: [{ connector: 'xlr3', direction: 'in', count: 8, signal: 'audio' }],
        power_inlet: 'attached_schuko',
      }, (key) => key)

      expect(groups.find((group) => group.key === 'connectors').fields).toEqual([
        {
          key: 'connectors',
          label: 'inventory.specConnectors',
          value: '8 × xlr3 (in) · audio',
        },
        {
          key: 'power_inlet',
          label: 'inventory.specPowerInlet',
          value: 'attached_schuko',
        },
      ])
    })
  })

  it('calculates free-field throw from max SPL and target SPL', () => {
    expect(calculateSpeakerThrow(100, 94)).toBe(2)
    expect(calculateSpeakerThrow(100, 100)).toBe(1)
    expect(calculateSpeakerThrow(94, 100)).toBe(0.5)
  })

  it('does not calculate throw when either SPL value is missing or invalid', () => {
    expect(calculateSpeakerThrow(null, 94)).toBeNull()
    expect(calculateSpeakerThrow(100, null)).toBeNull()
    expect(calculateSpeakerThrow('not-a-number', 94)).toBeNull()
    expect(calculateSpeakerThrow(100, 'not-a-number')).toBeNull()
  })

  it('removes manual throw mode with the speaker specification group', () => {
    expect(removeSpecGroup({ throw_m: 12, throw_m_manual: true, spk_power_w: 500 }, 'speaker')).toEqual({})
  })

  it('uses a manually entered throw only when manual mode is enabled', () => {
    expect(getSpeakerThrowValue({ throw_m: 12, throw_m_manual: true }, 10)).toBe(12)
    expect(getSpeakerThrowValue({ throw_m: 12 }, 10)).toBe(10)
    expect(setSpeakerThrowManualMode({ throw_m: 12 }, true, 10)).toEqual({
      throw_m: 10,
      throw_m_manual: true,
    })
    expect(setSpeakerThrowManualMode({ throw_m: 12, throw_m_manual: true }, false, 10)).toEqual({
      throw_m: 10,
    })
  })

  describe('video product specifications', () => {
    it('exposes separate video mixer input and output counts', () => {
      const videoMixerFields = PRODUCT_SPEC_GROUPS.find((group) => group.key === 'video_mixer').fields

      expect(videoMixerFields).toEqual(['vm_inputs', 'vm_outputs'])
      expect(PRODUCT_SPEC_FIELDS.vm_inputs.type).toBe('number')
      expect(PRODUCT_SPEC_FIELDS.vm_outputs.type).toBe('number')
    })

    it('exposes projector throw, aspect ratio, and lens shift specs', () => {
      const videoFields = PRODUCT_SPEC_GROUPS.find((group) => group.key === 'video').fields

      expect(videoFields).toContain('proj_throw_ratio_min')
      expect(videoFields).toContain('proj_throw_ratio_max')
      expect(videoFields).toContain('proj_aspect_ratio')
      expect(videoFields).toContain('proj_lens_shift_horizontal_pct')
      expect(videoFields).toContain('proj_lens_shift_vertical_pct')
      expect(videoFields).not.toContain('vid_throw_ratio')
      expect(PRODUCT_SPEC_FIELDS).not.toHaveProperty('vid_throw_ratio')
      expect(PRODUCT_SPEC_FIELDS.proj_throw_ratio_min.type).toBe('number')
      expect(PRODUCT_SPEC_FIELDS.proj_throw_ratio_max.type).toBe('number')
      expect(PRODUCT_SPEC_FIELDS.proj_aspect_ratio.type).toBe('number')
      expect(PRODUCT_SPEC_FIELDS.proj_lens_shift_horizontal_pct.unit).toBe('%')
      expect(PRODUCT_SPEC_FIELDS.proj_lens_shift_vertical_pct.unit).toBe('%')
    })

    it('stores fixture type and channel modes as structured specs', () => {
      const lightingFields = PRODUCT_SPEC_GROUPS.find((group) => group.key === 'lighting').fields
      expect(lightingFields).toContain('fixture_type')
      expect(lightingFields).toContain('channel_modes')
      expect(PRODUCT_SPEC_FIELDS.fixture_type.type).toBe('text')
      expect(PRODUCT_SPEC_FIELDS.channel_modes.type).toBe('channel_modes')

      let specs = { fixture_type: 'MAC Aura' }
      specs = addFixtureChannelMode(specs)
      specs = updateFixtureChannelMode(specs, 0, 'name', 'Mode 1')
      specs = updateFixtureChannelMode(specs, 0, 'footprint', '16')
      expect(specs).toEqual({
        fixture_type: 'MAC Aura',
        channel_modes: [{ name: 'Mode 1', footprint: 16 }],
      })
      expect(getFixtureChannelModes(specs)).toEqual([{ name: 'Mode 1', footprint: 16 }])
      expect(removeFixtureChannelMode(specs, 0)).toEqual({ fixture_type: 'MAC Aura' })

      const translate = (key) => key === 'inventory.specLtDmxChannels' ? 'DMX channels' : key
      expect(productSpecDisplayGroups(specs, translate).find((group) => group.key === 'lighting').fields)
        .toContainEqual({
          key: 'channel_modes',
          label: 'inventory.specFixtureChannelModes',
          value: 'Mode 1: 16 DMX channels',
        })
    })

    it('exposes camera and lens geometry for camera coverage', () => {
      const cameraFields = PRODUCT_SPEC_GROUPS.find((group) => group.key === 'camera').fields
      const lensFields = PRODUCT_SPEC_GROUPS.find((group) => group.key === 'lens').fields

      expect(cameraFields).toEqual([
        'cam_aspect_ratio',
        'cam_sensor_diagonal_mm',
        'cam_sensor_width_mm',
        'cam_max_distance_m',
      ])
      expect(lensFields).toEqual(['lens_focal_length_min_mm', 'lens_focal_length_max_mm'])
      expect(PRODUCT_SPEC_FIELDS.cam_sensor_width_mm.unit).toBe('mm')
      expect(PRODUCT_SPEC_FIELDS.cam_sensor_diagonal_mm.unit).toBe('mm')
      expect(PRODUCT_SPEC_FIELDS.cam_max_distance_m.unit).toBe('m')
      expect(PRODUCT_SPEC_FIELDS.lens_focal_length_min_mm.unit).toBe('mm')
      expect(PRODUCT_SPEC_FIELDS.lens_focal_length_max_mm.unit).toBe('mm')
    })

    it('calculates and persists sensor width from aspect ratio and diagonal size', () => {
      expect(calculateCameraSensorWidth('3:2', 28.2)).toBe(23.46)
      expect(calculateCameraSensorWidth('16:9', 15.86)).toBe(13.82)
      expect(calculateCameraSensorWidth('4:3', 15.86)).toBe(12.69)
      expect(calculateCameraSensorWidth('invalid', 15.86)).toBeNull()
      expect(calculateCameraSensorWidth('3:2', null)).toBeNull()

      const specs = {
        cam_aspect_ratio: '3:2',
        cam_sensor_diagonal_mm: 28.2,
        cam_sensor_width_mm: 23.5,
      }
      expect(getCameraSensorWidth(specs)).toBe(23.46)
      expect(withCalculatedCameraSensorWidth(specs)).toEqual({
        ...specs,
        cam_sensor_width_mm: 23.46,
      })
      expect(specs.cam_sensor_width_mm).toBe(23.5)
    })

    it('formats all populated camera and lens specs for product info', () => {
      const translate = (key) => ({
        'inventory.specGroupCamera': 'Camera',
        'inventory.specCamSensorWidth': 'Sensor Width (mm)',
        'inventory.specCamAspectRatio': 'Sensor Aspect Ratio',
        'inventory.specCamSensorDiagonal': 'Sensor Diagonal (mm)',
        'inventory.specGroupLens': 'Lens',
        'inventory.specLensFocalLengthMin': 'Minimum Focal Length (mm)',
        'common.true': 'True',
      }[key] || key)

      expect(productSpecDisplayGroups({
        cam_aspect_ratio: '3:2',
        cam_sensor_diagonal_mm: 28.2,
        cam_max_distance_m: 0,
        lens_focal_length_min_mm: 24,
        lens_focal_length_max_mm: 70,
        spk_flyable: true,
      }, translate)).toEqual([
        {
          key: 'speaker',
          label: 'inventory.specGroupSpeaker',
          fields: [{ key: 'spk_flyable', label: 'inventory.specSpkFlyable', value: 'True' }],
        },
        {
          key: 'camera',
          label: 'Camera',
          fields: [
            { key: 'cam_aspect_ratio', label: 'Sensor Aspect Ratio', value: '3:2' },
            { key: 'cam_sensor_diagonal_mm', label: 'Sensor Diagonal (mm)', value: 28.2 },
            { key: 'cam_sensor_width_mm', label: 'Sensor Width (mm)', value: 23.46 },
            { key: 'cam_max_distance_m', label: 'inventory.specCamMaxDistance', value: 0 },
          ],
        },
        {
          key: 'lens',
          label: 'Lens',
          fields: [
            { key: 'lens_focal_length_min_mm', label: 'Minimum Focal Length (mm)', value: 24 },
            { key: 'lens_focal_length_max_mm', label: 'inventory.specLensFocalLengthMax', value: 70 },
          ],
        },
      ])
    })
  })

  describe('stagebox digital I/O specifications', () => {
    it('offers the shared digital-transport vocabulary without console cards', () => {
      expect(STAGEWIRE_STAGEBOX_PROTOCOLS).toEqual(['dsnake', 'dante', 'aes50', 'avb', 'madi'])
    })

    it('keeps every stagebox protocol selectable as a connector (R4 vocabulary match)', () => {
      for (const proto of STAGEWIRE_STAGEBOX_PROTOCOLS) {
        expect(STAGEWIRE_CONNECTOR_OPTIONS).toContain(proto)
      }
      // No console-card types leak into the stagebox vocabulary.
      expect(STAGEWIRE_STAGEBOX_PROTOCOLS).not.toContain('io_card')
      expect(STAGEWIRE_STAGEBOX_PROTOCOLS).not.toContain('option_card')
      expect(STAGEWIRE_STAGEBOX_PROTOCOLS).not.toContain('waves')
    })

    it('adds, mutates, and removes digital I/O ports', () => {
      let specs = { sb_inputs: 32 }
      expect(getStageboxSpec(specs)).toBeNull()
      // Adding the block does not clobber sibling flat stagebox fields.
      specs = addStageboxSpec(specs)
      expect(specs.sb_inputs).toBe(32)
      expect(getStageboxSpec(specs)).toEqual({ digital_io: [] })

      specs = addStageboxDigitalPort(specs)
      expect(getStageboxDigitalPorts(specs)).toEqual([
        { protocol: 'dsnake', channels_in: null, channels_out: null, name: '', role: null, max_cable_m: null },
      ])

      specs = updateStageboxDigitalPort(specs, 0, 'channels_in', '48')
      specs = updateStageboxDigitalPort(specs, 0, 'channels_out', '24')
      specs = updateStageboxDigitalPort(specs, 0, 'protocol', 'dante')
      expect(getStageboxDigitalPorts(specs)).toEqual([
        { protocol: 'dante', channels_in: 48, channels_out: 24, name: '', role: null, max_cable_m: null },
      ])

      // Unknown field is ignored (never mutates).
      const unchanged = updateStageboxDigitalPort(specs, 0, 'bogus', 'x')
      expect(unchanged).toEqual(specs)

      specs = removeStageboxDigitalPort(specs, 0)
      expect(getStageboxDigitalPorts(specs)).toEqual([])

      specs = removeStageboxSpec(specs)
      expect(getStageboxSpec(specs)).toBeNull()
      expect(specs.sb_inputs).toBe(32)
    })

    it('never mutates the input specs object', () => {
      const original = { stagebox: { digital_io: [] } }
      const next = addStageboxDigitalPort(original)
      expect(original.stagebox.digital_io).toEqual([])
      expect(getStageboxDigitalPorts(next)).toHaveLength(1)
    })

    it('describes the digital I/O for product info', () => {
      const translate = (key) => ({
        'inventory.specStageboxDigitalIoShort': 'links',
      }[key] || key)
      const specs = {
        stagebox: {
          digital_io: [
            { protocol: 'dsnake', channels_in: 48, channels_out: 24 },
            { protocol: 'dante', channels_in: 64, channels_out: 64 },
          ],
        },
      }
      expect(describeStageboxSpec(specs, translate)).toBe(
        '2 links: dsnake 48in/24out, dante 64in/64out',
      )
      expect(describeStageboxSpec({ sb_inputs: 8 }, translate)).toBe('')
    })

    it('surfaces the stagebox group in display groups from the structured block alone', () => {
      const translate = (key) => ({
        'inventory.specStageboxDigitalIo': 'Digital I/O',
        'inventory.specStageboxDigitalIoShort': 'links',
      }[key] || key)
      const groups = productSpecDisplayGroups({
        stagebox: { digital_io: [{ protocol: 'dsnake', channels_in: 48, channels_out: 24 }] },
      }, translate)
      const stagebox = groups.find((group) => group.key === 'stagebox')
      expect(stagebox).toBeDefined()
      expect(stagebox.fields).toContainEqual({
        key: 'digital_io',
        label: 'Digital I/O',
        value: '1 links: dsnake 48in/24out',
      })
    })
  })
})

describe('chained-link capabilities (dSnake role, cable limit, device class)', () => {
  it('offers exactly the roles and device classes the backend accepts', () => {
    expect(DIGITAL_PORT_ROLES).toEqual(['uplink', 'downlink', 'monitor'])
    expect(DEVICE_CLASSES).toEqual(['stagebox', 'mixer', 'personal_monitor'])
    expect(PRODUCT_SPEC_FIELDS.device_class.options).toEqual(DEVICE_CLASSES)
  })

  it('lets a stagebox or a mixer product set its device class', () => {
    const groups = Object.fromEntries(PRODUCT_SPEC_GROUPS.map((g) => [g.key, g.fields]))
    expect(groups.stagebox).toContain('device_class')
    expect(groups.mixer).toContain('device_class')
  })

  it('sets a stagebox port role and a fractional cable limit, and clears the role', () => {
    let specs = addStageboxDigitalPort(addStageboxSpec({}))
    specs = updateStageboxDigitalPort(specs, 0, 'role', 'uplink')
    specs = updateStageboxDigitalPort(specs, 0, 'max_cable_m', '97.5')
    expect(getStageboxDigitalPorts(specs)[0]).toMatchObject({ role: 'uplink', max_cable_m: 97.5 })
    // an unknown role is refused (stored as null), an emptied one clears it
    specs = updateStageboxDigitalPort(specs, 0, 'role', 'boss')
    expect(getStageboxDigitalPorts(specs)[0].role).toBeNull()
    specs = updateStageboxDigitalPort(specs, 0, 'role', 'downlink')
    specs = updateStageboxDigitalPort(specs, 0, 'role', null)
    expect(getStageboxDigitalPorts(specs)[0].role).toBeNull()
    specs = updateStageboxDigitalPort(specs, 0, 'max_cable_m', '')
    expect(getStageboxDigitalPorts(specs)[0].max_cable_m).toBeNull()
  })

  it('sets a mixer expansion port role and cable limit the same way', () => {
    let specs = addMixerExpansionPort(addMixerSpec({}))
    expect(getMixerExpansionPorts(specs)[0]).toMatchObject({ role: null, max_cable_m: null })
    specs = updateMixerExpansionPort(specs, 0, 'role', 'downlink')
    specs = updateMixerExpansionPort(specs, 0, 'max_cable_m', '100')
    expect(getMixerExpansionPorts(specs)[0]).toMatchObject({ role: 'downlink', max_cable_m: 100 })
    specs = updateMixerExpansionPort(specs, 0, 'role', 'sideways')
    expect(getMixerExpansionPorts(specs)[0].role).toBeNull()
  })
})
