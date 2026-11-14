import { useEffect, useState } from 'react'
import './App.css'

const API_URL = import.meta.env.VITE_API_URL || ''

const emptyForm = { name: '', description: '', price: '' }

function App() {
  const [items, setItems] = useState([])
  const [form, setForm] = useState(emptyForm)
  const [editingId, setEditingId] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  async function loadItems() {
    try {
      setLoading(true)
      setError('')
      const response = await fetch(`${API_URL}/api/items`)
      if (!response.ok) throw new Error('Failed to load items')
      setItems(await response.json())
    } catch (err) {
      setError(`${err.message}. Check whether the backend is running.`)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let cancelled = false

    fetch(`${API_URL}/api/items`)
      .then((response) => {
        if (!response.ok) throw new Error('Failed to load items')
        return response.json()
      })
      .then((data) => {
        if (!cancelled) setItems(data)
      })
      .catch((err) => {
        if (!cancelled) {
          setError(`${err.message}. Check whether the backend is running.`)
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [])

  function handleChange(event) {
    setForm({ ...form, [event.target.name]: event.target.value })
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    setSuccess('')

    if (!form.name.trim() || !form.description.trim() || form.price === '') {
      setError('Please fill in all fields.')
      return
    }

    const price = Number(form.price)
    if (!Number.isFinite(price) || price < 0) {
      setError('Please enter a valid non-negative price.')
      return
    }

    const isEditing = editingId !== null
    const url = isEditing
      ? `${API_URL}/api/items/${editingId}`
      : `${API_URL}/api/items`

    try {
      setSaving(true)
      const response = await fetch(url, {
        method: isEditing ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: form.name.trim(),
          description: form.description.trim(),
          price
        })
      })

      if (!response.ok) {
        const data = await response.json().catch(() => ({}))
        throw new Error(data.detail || 'Unable to save item')
      }

      setForm(emptyForm)
      setEditingId(null)
      setSuccess(isEditing ? 'Item updated successfully.' : 'Item added successfully.')
      await loadItems()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  function handleEdit(item) {
    setForm({
      name: item.name,
      description: item.description,
      price: String(item.price)
    })
    setEditingId(item.id)
    setError('')
    setSuccess('')
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  async function handleDelete(id) {
    if (!window.confirm('Are you sure you want to delete this item?')) return

    try {
      setError('')
      setSuccess('')
      const response = await fetch(`${API_URL}/api/items/${id}`, {
        method: 'DELETE'
      })

      if (!response.ok) throw new Error('Unable to delete item')

      setSuccess('Item deleted successfully.')
      if (editingId === id) {
        setEditingId(null)
        setForm(emptyForm)
      }
      await loadItems()
    } catch (err) {
      setError(err.message)
    }
  }

  function cancelEdit() {
    setEditingId(null)
    setForm(emptyForm)
    setError('')
    setSuccess('')
  }

  const totalValue = items.reduce(
    (total, item) => total + Number(item.price || 0),
    0
  )

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-icon">I</span>
          <span>ItemSpace</span>
        </div>

        <p className="sidebar-label">WORKSPACE</p>
        <div className="nav-item active">▦ &nbsp; Inventory</div>

        <div className="sidebar-bottom">
          <span className="status-dot" />
          API Connection
          <span className="status-text">Active UI</span>
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>
            <p className="breadcrumb">Workspace / Inventory</p>
            <h1>Inventory Management</h1>
            <p className="subtitle">Manage and organize your items in one place.</p>
          </div>
          <div className="user-avatar">U</div>
        </header>

        <section className="stats">
          <div className="stat-card">
            <span className="stat-label">TOTAL ITEMS</span>
            <strong>{items.length}</strong>
            <span className="stat-note">Items in inventory</span>
          </div>
          <div className="stat-card">
            <span className="stat-label">TOTAL VALUE</span>
            <strong>${totalValue.toFixed(2)}</strong>
            <span className="stat-note">Combined item value</span>
          </div>
          <div className="stat-card">
            <span className="stat-label">SYSTEM STATUS</span>
            <strong className="status-value">Inventory</strong>
            <span className="stat-note">Management dashboard</span>
          </div>
        </section>

        {error && <div className="alert error">{error}</div>}
        {success && <div className="alert success">{success}</div>}

        <section className="content-grid">
          <div className="panel form-panel">
            <div className="panel-heading">
              <div>
                <h2>{editingId !== null ? 'Edit Item' : 'Add New Item'}</h2>
                <p>Enter the item details below.</p>
              </div>
              <span className="heading-icon">＋</span>
            </div>

            <form onSubmit={handleSubmit}>
              <label htmlFor="name">Item Name</label>
              <input
                id="name"
                name="name"
                value={form.name}
                onChange={handleChange}
                placeholder="e.g. Wireless Keyboard"
                maxLength={100}
              />

              <label htmlFor="description">Description</label>
              <textarea
                id="description"
                name="description"
                value={form.description}
                onChange={handleChange}
                placeholder="Enter item description"
                rows="4"
                maxLength={500}
              />

              <label htmlFor="price">Price ($)</label>
              <input
                id="price"
                name="price"
                type="number"
                min="0"
                step="0.01"
                value={form.price}
                onChange={handleChange}
                placeholder="0.00"
              />

              <button className="primary-button" type="submit" disabled={saving}>
                {saving ? 'Saving...' : editingId !== null ? 'Update Item' : 'Add Item'}
              </button>

              {editingId !== null && (
                <button className="secondary-button" type="button" onClick={cancelEdit}>
                  Cancel
                </button>
              )}
            </form>
          </div>

          <div className="panel list-panel">
            <div className="panel-heading">
              <div>
                <h2>Item List</h2>
                <p>All items currently in your inventory.</p>
              </div>
              <span className="count-badge">{items.length} items</span>
            </div>

            {loading ? (
              <div className="empty-state">Loading items...</div>
            ) : items.length === 0 ? (
              <div className="empty-state">
                <span className="empty-icon">▤</span>
                <h3>No items yet</h3>
                <p>Add your first item using the form.</p>
              </div>
            ) : (
              <div className="item-list">
                {items.map((item) => (
                  <article className="item-card" key={item.id}>
                    <div className="item-info">
                      <div className="item-icon">▣</div>
                      <div className="item-details">
                        <h3>{item.name}</h3>
                        <p>{item.description}</p>
                        <strong>${Number(item.price).toFixed(2)}</strong>
                      </div>
                    </div>
                    <div className="item-actions">
                      <button
                        className="edit-button"
                        type="button"
                        onClick={() => handleEdit(item)}
                      >
                        Edit
                      </button>
                      <button
                        className="delete-button"
                        type="button"
                        onClick={() => handleDelete(item.id)}
                      >
                        Delete
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </div>
        </section>

        <footer className="footer">
          ItemSpace Inventory Management · Laboratory Work 4
        </footer>
      </main>
    </div>
  )
}

export default App
