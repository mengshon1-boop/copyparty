def parse_delete_response(responseText, current_vp):
    """模拟前端 browser.js 中的 parse_delete_response 函数"""
    try:
        import json
        data = json.loads(responseText)
        if isinstance(data.get('success'), bool):
            return {
                'success': data['success'],
                'path': current_vp,
                'error': data.get('error'),
                'data': data
            }
    except:
        pass

    if 'deleted 0 files (and 0' in responseText:
        return {
            'success': False,
            'path': current_vp,
            'error': 'No files deleted',
            'is_xbd': True
        }

    return {
        'success': True,
        'path': current_vp,
        'error': None,
        'data': None
    }


def parse_paste_response(responseText, source, dest):
    """模拟前端 browser.js 中的 parse_paste_response 函数"""
    try:
        import json
        data = json.loads(responseText)
        if isinstance(data.get('success'), bool):
            return {
                'success': data['success'],
                'source': source,
                'destination': dest,
                'error': data.get('error'),
                'data': data
            }
    except:
        pass

    if responseText == 'k' or responseText == 'k\r\n':
        return {
            'success': True,
            'source': source,
            'destination': dest,
            'error': None,
            'data': None
        }

    return {
        'success': False,
        'source': source,
        'destination': dest,
        'error': responseText,
        'data': None
    }


def show_delete_summary(results):
    """模拟前端 browser.js 中的 show_delete_summary 函数逻辑"""
    success_count = 0
    error_count = 0
    success_items = []
    error_items = []

    for r in results:
        if r['success']:
            success_count += 1
            success_items.append(r)
        else:
            error_count += 1
            error_items.append(r)

    total_files = 0
    total_folders = 0
    for item in success_items:
        if item.get('data'):
            total_files += item['data'].get('files_deleted', 0)
            total_folders += item['data'].get('folders_ok', 0)

    msg = []
    if success_count > 0:
        s = '✅ {} 项删除成功'.format(success_count)
        if total_files > 0:
            s += ' (共 {} 个文件)'.format(total_files)
        if total_folders > 0:
            s += ' ({} 个文件夹)'.format(total_folders)
        msg.append(s)

    if error_count > 0:
        msg.append('❌ {} 项删除失败:'.format(error_count))
        for err in error_items:
            err_msg = err.get('error') or '未知错误'
            msg.append('  • {}: {}'.format(err['path'], err_msg))

    full_msg = '\n'.join(msg)
    
    if error_count == 0:
        status = 'success'
    elif success_count == 0:
        status = 'error'
    else:
        status = 'partial'

    return {
        'success_count': success_count,
        'error_count': error_count,
        'total_files': total_files,
        'total_folders': total_folders,
        'message': full_msg,
        'status': status,
        'error_details': [(e['path'], e.get('error')) for e in error_items]
    }


def show_paste_summary(results, is_copy=False):
    """模拟前端 browser.js 中的 show_paste_summary 函数逻辑"""
    success_count = 0
    error_count = 0
    success_items = []
    error_items = []

    for r in results:
        if r['success']:
            success_count += 1
            success_items.append(r)
        else:
            error_count += 1
            error_items.append(r)

    total_files = 0
    for item in success_items:
        if item.get('data'):
            total_files += item['data'].get('files_processed', 0)

    op_name = '复制' if is_copy else '移动'
    msg = []
    if success_count > 0:
        s = '✅ {} 项{}成功'.format(success_count, op_name)
        if total_files > 0:
            s += ' (共 {} 个文件)'.format(total_files)
        msg.append(s)

    if error_count > 0:
        msg.append('❌ {} 项{}失败:'.format(error_count, op_name))
        for err in error_items:
            err_msg = err.get('error') or '未知错误'
            msg.append('  • {} → {}: {}'.format(err['source'], err['destination'], err_msg))

    full_msg = '\n'.join(msg)
    
    if error_count == 0:
        status = 'success'
    elif success_count == 0:
        status = 'error'
    else:
        status = 'partial'

    return {
        'success_count': success_count,
        'error_count': error_count,
        'total_files': total_files,
        'message': full_msg,
        'status': status,
        'error_details': [(e['source'], e['destination'], e.get('error')) for e in error_items]
    }
