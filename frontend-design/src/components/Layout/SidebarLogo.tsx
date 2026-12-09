import { MessageOutlined } from '@ant-design/icons'
import { motion } from 'framer-motion'

interface SidebarLogoProps {
  collapsed: boolean
}

export function SidebarLogo({ collapsed }: SidebarLogoProps) {
  return (
    <div className="flex items-center gap-3 px-5 h-16">
      <motion.div
        className="w-9 h-9 rounded-xl bg-gradient-to-br from-primary-400 to-primary-600 flex items-center justify-center shadow-lg shadow-primary-500/30"
        whileHover={{ scale: 1.05 }}
        whileTap={{ scale: 0.95 }}
      >
        <MessageOutlined className="text-white text-lg" />
      </motion.div>
      {!collapsed && (
        <motion.span
          initial={{ opacity: 0, x: -10 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: -10 }}
          className="text-white font-semibold text-sm tracking-wide whitespace-nowrap"
        >
          客服助手
        </motion.span>
      )}
    </div>
  )
}
