class FileNode:
    def __init__(self, name, is_dir=False, parent=None, owner="root", group="admin", perms="755"):
        self.name = name
        self.is_dir = is_dir
        self.parent = parent
        self.children = {}
        self.size = 0
        self.inode_block = None
        self.owner = owner
        self.group = group
        self.perms = perms
        self.encrypted = False
