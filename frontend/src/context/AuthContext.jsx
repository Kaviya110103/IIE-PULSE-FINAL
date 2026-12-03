import { createContext, useContext, useState, useEffect } from 'react'
import api, { clearAuthStorage, getApiErrorMessage, logoutSession, resetInactivityTimer } from '../api/client'

const AuthContext = createContext(null)

const getBrowserDeviceId = () => {
  const key = 'iie_device_id'
  let deviceId = localStorage.getItem(key)
  if (!deviceId) {
    deviceId = `web-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`
    localStorage.setItem(key, deviceId)
  }
  return deviceId
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)

  const acceptStudentSession = (data) => {
    const { access, refresh, ...identity } = data
    localStorage.setItem('access', access)
    localStorage.setItem('refresh', refresh)
    localStorage.setItem('user', JSON.stringify(identity))
    setUser(identity)
    resetInactivityTimer()
    return identity
  }

  useEffect(() => {
    if (user?.user_type !== 'public' || !user.public_session) return
    let cancelled = false
    let pending = false
    const refreshPublic = async () => {
      if (pending) return
      pending = true
      try {
        const { data } = await api.post('/public-users/login/', {
          username: user.username, public_session: user.public_session,
          device_id: getBrowserDeviceId(),
        })
        if (!cancelled && data.data?.user_type === 'student') acceptStudentSession(data.data)
      } catch { /* Keep the public session on transient failures. */ }
      finally { pending = false }
    }
    refreshPublic()
    const timer = setInterval(refreshPublic, 30000)
    window.addEventListener('focus', refreshPublic)
    return () => { cancelled = true; clearInterval(timer); window.removeEventListener('focus', refreshPublic) }
  }, [user?.user_type, user?.public_session])

  useEffect(() => {
    let cancelled = false

    const bootstrap = async () => {
      const access = localStorage.getItem('access')
      const refresh = localStorage.getItem('refresh')
      let storedUser = null

      try {
        storedUser = JSON.parse(localStorage.getItem('user') || 'null')
      } catch {
        storedUser = null
      }

      if (storedUser?.user_type === 'public' && storedUser.username) {
        if (!cancelled) {
          setUser(storedUser)
          setLoading(false)
        }
        return
      }

      if (!storedUser || (!access && !refresh)) {
        localStorage.removeItem('user')
        if (!cancelled) {
          setUser(null)
          setLoading(false)
        }
        return
      }

      try {
        if (!access && refresh) {
          const { data } = await api.post('/auth/refresh/', { refresh })
          localStorage.setItem('access', data.access)
        } else if (!access) {
          throw new Error('Session expired')
        }

        const verifyPath =
          storedUser.user_type === 'admin'
            ? '/dashboard/admin/'
            : storedUser.user_type === 'student'
              ? '/dashboard/student/'
              : storedUser.designation === 'counselor'
                ? '/dashboard/counselor/'
                : '/dashboard/employee/'

        await api.get(verifyPath)

        resetInactivityTimer()
        if (!cancelled) setUser(storedUser)
      } catch {
        clearAuthStorage()
        if (!cancelled) setUser(null)
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    bootstrap()
    return () => { cancelled = true }
  }, [])

  const login = async (username, password, user_type) => {
    setLoading(true)
    try {
      const credentials = {
        username, password, user_type,
        ...(user_type === 'student' ? { device_id: getBrowserDeviceId() } : {}),
      }
      let loginResponse
      for (let attempt = 0; attempt < 3; attempt += 1) {
        try {
          loginResponse = await api.post('/auth/login/', credentials, { timeout: 20000 })
          break
        } catch (error) {
          if (attempt === 2 || (error.response && error.response.status < 500)) throw error
          await new Promise(resolve => setTimeout(resolve, 400 * (attempt + 1)))
        }
      }
      const { data } = loginResponse
      localStorage.setItem('access', data.access)
      localStorage.setItem('refresh', data.refresh)
      const userData = { ...data }
      delete userData.access
      delete userData.refresh
      localStorage.setItem('user', JSON.stringify(userData))
      setUser(userData)
      resetInactivityTimer()
      return { success: true, data: userData }
    } catch (err) {
      // Public-user fallback is only for credentials that are not a student
      // account. Do not hide a real student login restriction behind 401.
      if (user_type === 'student' && err.response?.status === 401) {
        try {
          const { data } = await api.post('/public-users/login/', { username, password, device_id: getBrowserDeviceId() })
          if (data.data?.user_type === 'student') {
            return { success: true, data: acceptStudentSession(data.data) }
          }
          const publicUser = { ...(data?.data || {}), user_type: 'public' }
          if (!publicUser.username) throw new Error('Invalid public-user session')
          localStorage.removeItem('access')
          localStorage.removeItem('refresh')
          localStorage.setItem('user', JSON.stringify(publicUser))
          setUser(publicUser)
          return { success: true, data: publicUser }
        } catch (publicError) {
          return { success: false, error: getApiErrorMessage(publicError, getApiErrorMessage(err, 'Login failed')) }
        }
      }
      return { success: false, error: getApiErrorMessage(err, 'Login failed') }
    } finally {
      setLoading(false)
    }
  }

  const logout = async () => {
    if (user?.user_type === 'public') {
      try {
        await api.post('/public-users/logout/', { username: user.username })
      } finally {
        clearAuthStorage()
        setUser(null)
        window.location.replace('/login')
      }
      return
    }
    await logoutSession({ redirect: false })
    setUser(null)
    window.location.replace('/login')
  }

  return (
    <AuthContext.Provider value={{ user, login, logout, loading }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)
